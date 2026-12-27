package cn.chunkao;

import com.fasterxml.jackson.core.type.TypeReference;
import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import jakarta.annotation.PreDestroy;
import org.apache.pdfbox.Loader;
import org.apache.pdfbox.rendering.ImageType;
import org.apache.pdfbox.rendering.PDFRenderer;
import org.springframework.core.env.Environment;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.jdbc.support.GeneratedKeyHolder;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import javax.imageio.ImageIO;
import java.awt.image.BufferedImage;
import java.io.*;
import java.nio.charset.StandardCharsets;
import java.nio.file.*;
import java.sql.PreparedStatement;
import java.sql.Statement;
import java.util.*;
import java.util.concurrent.*;

/**
 * 试卷 OCR 异步任务调度、结构化题目入库与原题区域高清裁剪服务。
 */
@Service
public class PaperOcrService {
    private final JdbcTemplate db;
    private final ObjectMapper json;
    private final Environment env;
    // 有界单线程队列，避免 GPU 显存并发溢出与 CPU 过载
    private final ExecutorService executor = Executors.newSingleThreadExecutor(r -> {
        Thread t = new Thread(r, "paper-ocr-worker");
        t.setDaemon(true);
        return t;
    });
    // 防止同一份试卷同时运行多个 OCR 任务
    private final Set<Long> activePapers = ConcurrentHashMap.newKeySet();

    // 轻量级裁剪结果缓存（最多缓存 120 张裁剪图，避免反复渲染同一 PDF 页）
    private final Map<String, byte[]> cropCache = Collections.synchronizedMap(new LinkedHashMap<>(128, 0.75f, true) {
        @Override
        protected boolean removeEldestEntry(Map.Entry<String, byte[]> eldest) {
            return size() > 120;
        }
    });

    public PaperOcrService(JdbcTemplate db, ObjectMapper json, Environment env) {
        this.db = db;
        this.json = json;
        this.env = env;
    }

    @PreDestroy
    public void shutdown() {
        executor.shutdownNow();
    }

    public record JobStatus(long id, long paperId, String status, int totalPages, int donePages,
                            int parsedCount, int reviewCount, String errorMessage, String startedAt, String finishedAt) {}

    public record Summary(long paperId, int totalQuestions, int autoOkCount, int needsReviewCount,
                          int reviewedCount, int missingCount, JobStatus latestJob) {}

    public JobStatus latestJob(long paperId) {
        var list = db.query("""
            select id,paper_id,status,total_pages,done_pages,parsed_count,review_count,error_message,started_at,finished_at
            from paper_ocr_jobs where paper_id=? order by id desc limit 1
            """, (rs, i) -> new JobStatus(
            rs.getLong("id"), rs.getLong("paper_id"), rs.getString("status"),
            rs.getInt("total_pages"), rs.getInt("done_pages"), rs.getInt("parsed_count"),
            rs.getInt("review_count"), rs.getString("error_message"),
            String.valueOf(rs.getTimestamp("started_at")),
            rs.getTimestamp("finished_at") == null ? null : String.valueOf(rs.getTimestamp("finished_at"))
        ), paperId);
        return list.isEmpty() ? null : list.getFirst();
    }

    public Map<Long, Summary> summaries() {
        Map<Long, int[]> counts = new HashMap<>();
        db.query("""
            select paper_id,
                   count(*) as total,
                   sum(case when review_status='AUTO_OK' then 1 else 0 end) as auto_ok,
                   sum(case when review_status='NEEDS_REVIEW' then 1 else 0 end) as needs_review,
                   sum(case when review_status='REVIEWED' then 1 else 0 end) as reviewed,
                   sum(case when review_status='MISSING' then 1 else 0 end) as missing
            from paper_questions group by paper_id
            """, rs -> {
            counts.put(rs.getLong("paper_id"), new int[]{
                rs.getInt("total"), rs.getInt("auto_ok"),
                rs.getInt("needs_review"), rs.getInt("reviewed"), rs.getInt("missing")
            });
        });
        Map<Long, JobStatus> jobs = new HashMap<>();
        db.query("""
            select j.id,j.paper_id,j.status,j.total_pages,j.done_pages,j.parsed_count,j.review_count,
                   j.error_message,j.started_at,j.finished_at
            from paper_ocr_jobs j
            where j.id in (select max(id) from paper_ocr_jobs group by paper_id)
            """, rs -> {
            long pid = rs.getLong("paper_id");
            jobs.put(pid, new JobStatus(
                rs.getLong("id"), pid, rs.getString("status"),
                rs.getInt("total_pages"), rs.getInt("done_pages"), rs.getInt("parsed_count"),
                rs.getInt("review_count"), rs.getString("error_message"),
                String.valueOf(rs.getTimestamp("started_at")),
                rs.getTimestamp("finished_at") == null ? null : String.valueOf(rs.getTimestamp("finished_at"))
            ));
        });
        Set<Long> allIds = new HashSet<>(counts.keySet());
        allIds.addAll(jobs.keySet());
        Map<Long, Summary> out = new HashMap<>();
        for (Long pid : allIds) {
            int[] c = counts.getOrDefault(pid, new int[5]);
            out.put(pid, new Summary(pid, c[0], c[1], c[2], c[3], c[4], jobs.get(pid)));
        }
        return out;
    }

    /**
     * 触发后台异步 OCR 与题目结构化解析任务。
     */
    public JobStatus startJob(long paperId, boolean force) {
        var paperRows = db.queryForList("select pages from papers where id=?", Integer.class, paperId);
        if (paperRows.isEmpty()) throw new IllegalArgumentException("试卷不存在");
        int pages = paperRows.getFirst();

        if (!activePapers.add(paperId)) {
            JobStatus existing = latestJob(paperId);
            if (existing != null) return existing;
        }

        var keyHolder = new GeneratedKeyHolder();
        db.update(con -> {
            PreparedStatement ps = con.prepareStatement(
                "insert into paper_ocr_jobs(paper_id,status,total_pages,done_pages) values(?,?,?,0)",
                new String[]{"id"}
            );
            ps.setLong(1, paperId);
            ps.setString(2, "PENDING");
            ps.setInt(3, pages);
            return ps;
        }, keyHolder);
        long jobId = ((Number) Objects.requireNonNull(keyHolder.getKey())).longValue();

        executor.submit(() -> runJob(jobId, paperId, force));
        return latestJob(paperId);
    }

    private String resolvePython() {
        String configured = env.getProperty("planet.ocr.python", "");
        if (!configured.isBlank()) return configured;
        Path vlPy = Path.of("D:\\Myself\\PaddleOCR-VL\\py\\python.exe");
        if (Files.isRegularFile(vlPy)) return vlPy.toAbsolutePath().toString();
        Path local = Path.of(".tools", "py", "python.exe");
        if (Files.isRegularFile(local)) return local.toAbsolutePath().toString();
        return "python";
    }

    private Path resolveParseScript() {
        String configured = env.getProperty("planet.ocr.script", "");
        if (!configured.isBlank()) return Path.of(configured);
        return Path.of("scripts", "ocr", "parse.py").toAbsolutePath();
    }

    private void runJob(long jobId, long paperId, boolean force) {
        Path tempDir = null;
        try {
            db.update("update paper_ocr_jobs set status='RUNNING' where id=?", jobId);
            var row = db.queryForMap(
                "select source_pdf,pages,choices,points,written,answer_key,fingerprint from papers where id=?",
                paperId
            );
            byte[] pdfBytes = (byte[]) row.get("SOURCE_PDF");
            int choices = ((Number) row.get("CHOICES")).intValue();
            int points = ((Number) row.get("POINTS")).intValue();
            String written = String.valueOf(row.get("WRITTEN"));
            String answerKey = String.valueOf(row.get("ANSWER_KEY"));

            tempDir = Files.createTempDirectory("planet-ocr-" + paperId + "-");
            Path pdfPath = tempDir.resolve("paper.pdf");
            Path outPath = tempDir.resolve("parsed.json");
            Files.write(pdfPath, pdfBytes);

            List<String> cmd = new ArrayList<>();
            cmd.add(resolvePython());
            cmd.add("-X");
            cmd.add("utf8");
            cmd.add(resolveParseScript().toString());
            cmd.add("--pdf");
            cmd.add(pdfPath.toString());
            cmd.add("--cache-dir");
            cmd.add(Path.of("data", "ocr").toAbsolutePath().toString());
            cmd.add("--choices");
            cmd.add(String.valueOf(choices));
            cmd.add("--points");
            cmd.add(String.valueOf(points));
            cmd.add("--written");
            cmd.add(written);
            cmd.add("--answer-key");
            cmd.add(answerKey);
            cmd.add("--paper-id");
            cmd.add(String.valueOf(paperId));
            cmd.add("--workers");
            cmd.add("2");
            cmd.add("--out");
            cmd.add(outPath.toString());
            if (force) cmd.add("--force");

            ProcessBuilder pb = new ProcessBuilder(cmd);
            pb.redirectErrorStream(true);
            Process proc = pb.start();
            StringBuilder logBuf = new StringBuilder();
            try (BufferedReader br = new BufferedReader(new InputStreamReader(proc.getInputStream(), StandardCharsets.UTF_8))) {
                String line;
                while ((line = br.readLine()) != null) {
                    logBuf.append(line).append('\n');
                    if (line.startsWith("PROGRESS ")) {
                        String[] parts = line.split("\\s+");
                        if (parts.length >= 3) {
                            int done = Integer.parseInt(parts[1]);
                            int total = Integer.parseInt(parts[2]);
                            db.update("update paper_ocr_jobs set done_pages=?,total_pages=? where id=?", done, total, jobId);
                        }
                    }
                }
            }
            int code = proc.waitFor();
            if (code != 0 || !Files.isRegularFile(outPath)) {
                throw new RuntimeException("OCR 进程退出码 " + code + ": " + logBuf);
            }
            JsonNode root = json.readTree(Files.readString(outPath, StandardCharsets.UTF_8));
            int[] savedStats = saveParsedQuestions(paperId, root.get("questions"));
            db.update("""
                update paper_ocr_jobs
                set status='COMPLETED', done_pages=total_pages, parsed_count=?, review_count=?, finished_at=current_timestamp
                where id=?
                """, savedStats[0], savedStats[1], jobId);
        } catch (Exception e) {
            String msg = e.getMessage() == null ? e.toString() : e.getMessage();
            if (msg.length() > 4000) msg = msg.substring(0, 4000);
            db.update("""
                update paper_ocr_jobs set status='FAILED', error_message=?, finished_at=current_timestamp where id=?
                """, msg, jobId);
        } finally {
            activePapers.remove(paperId);
            if (tempDir != null) {
                try (var walk = Files.walk(tempDir)) {
                    walk.sorted(Comparator.reverseOrder()).forEach(p -> {
                        try { Files.deleteIfExists(p); } catch (IOException ignored) {}
                    });
                } catch (IOException ignored) {}
            }
        }
    }

    /**
     * 幂等入库结构化题目：严禁覆盖已人工校对 (REVIEWED) 的题目内容。
     * 返回 [有效识别题数, 待校对或缺失题数]。
     */
    @Transactional
    public int[] saveParsedQuestions(long paperId, JsonNode questionsNode) throws Exception {
        if (questionsNode == null || !questionsNode.isArray()) return new int[]{0, 0};

        // 读取已存在的题目状态与已有答案/解析，保护 REVIEWED 题目且避免重识别清空已有答案解析
        record ExistingQ(String status, String answer, String analysis, String answerSource) {}
        Map<Integer, ExistingQ> existingMap = new HashMap<>();
        db.query("select sort_order, review_status, answer, analysis, answer_source from paper_questions where paper_id=?", rs -> {
            existingMap.put(rs.getInt("sort_order"), new ExistingQ(
                rs.getString("review_status"),
                rs.getString("answer"),
                rs.getString("analysis"),
                rs.getString("answer_source")
            ));
        }, paperId);

        int parsed = 0;
        int needsReview = 0;

        for (JsonNode q : questionsNode) {
            int sortOrder = q.path("sortOrder").asInt();
            String sectionName = q.path("sectionName").asText("单选题");
            int sectionIndex = q.path("sectionIndex").asInt(0);
            String originalNumber = q.path("originalNumber").asText(String.valueOf(sortOrder + 1));
            String questionType = q.path("questionType").asText("SINGLE_CHOICE");
            String stem = q.path("stem").asText("");
            String optionsJson = json.writeValueAsString(q.path("options"));
            String answer = q.path("answer").asText("");
            String analysis = q.path("analysis").asText("");
            String answerSource = q.path("answerSource").asText("");
            if (answerSource.isBlank() && !answer.isBlank()) {
                answerSource = "STANDARD";
            }
            int points = q.path("points").asInt(2);
            int sourcePage = q.path("sourcePage").asInt(1);
            String sourceRegionsJson = json.writeValueAsString(q.path("sourceRegions"));
            boolean hasImage = q.path("hasImage").asBoolean(false);
            boolean hasCode = q.path("hasCode").asBoolean(false);
            double conf = q.path("ocrConfidence").asDouble(0.0);
            String reviewStatus = q.path("reviewStatus").asText("NEEDS_REVIEW");
            String rawOcrJson = json.writeValueAsString(q);

            ExistingQ prev = existingMap.get(sortOrder);
            if (prev != null && "REVIEWED".equals(prev.status())) {
                // 仅更新原始识别快照，绝不覆盖老师已人工校对的题干、选项、答案与解析
                db.update("""
                    update paper_questions set raw_ocr_json=?, source_page=?, source_regions_json=?
                    where paper_id=? and sort_order=?
                    """, rawOcrJson, sourcePage, sourceRegionsJson, paperId, sortOrder);
                parsed++;
                continue;
            }

            if (prev != null) {
                if (answer.isBlank() && prev.answer() != null && !prev.answer().isBlank()) {
                    answer = prev.answer();
                    answerSource = prev.answerSource() == null ? "" : prev.answerSource();
                }
                if (analysis.isBlank() && prev.analysis() != null && !prev.analysis().isBlank()) {
                    analysis = prev.analysis();
                }
            }

            if (!"MISSING".equals(reviewStatus)) parsed++;
            if ("NEEDS_REVIEW".equals(reviewStatus) || "MISSING".equals(reviewStatus)) needsReview++;

            if (prev != null) {
                db.update("""
                    update paper_questions
                    set section_name=?, section_index=?, original_number=?, question_type=?,
                        stem=?, options_json=?, answer=?, analysis=?, answer_source=?, points=?,
                        source_page=?, source_regions_json=?, has_image=?, has_code=?,
                        ocr_confidence=?, review_status=?, raw_ocr_json=?, updated_at=current_timestamp
                    where paper_id=? and sort_order=?
                    """, sectionName, sectionIndex, originalNumber, questionType,
                    stem, optionsJson, answer, analysis, answerSource, points,
                    sourcePage, sourceRegionsJson, hasImage, hasCode,
                    conf, reviewStatus, rawOcrJson, paperId, sortOrder);
            } else {
                db.update("""
                    insert into paper_questions(
                        paper_id, section_name, section_index, original_number, sort_order, question_type,
                        stem, options_json, answer, analysis, answer_source, points,
                        source_page, source_regions_json, has_image, has_code,
                        ocr_confidence, review_status, raw_ocr_json
                    ) values(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                    """, paperId, sectionName, sectionIndex, originalNumber, sortOrder, questionType,
                    stem, optionsJson, answer, analysis, answerSource, points,
                    sourcePage, sourceRegionsJson, hasImage, hasCode,
                    conf, reviewStatus, rawOcrJson);
            }
        }
        return new int[]{parsed, needsReview};
    }

    /**
     * 使用 PDFBox 裁剪指定页的归一化矩形区域，输出高清 PNG。
     */
    public byte[] cropRegion(long paperId, int page, double x1, double y1, double x2, double y2) throws IOException {
        x1 = Math.max(0.0, Math.min(0.98, x1));
        y1 = Math.max(0.0, Math.min(0.98, y1));
        x2 = Math.max(x1 + 0.02, Math.min(1.0, x2));
        y2 = Math.max(y1 + 0.02, Math.min(1.0, y2));

        String cacheKey = String.format(Locale.ROOT, "%d:%d:%.3f:%.3f:%.3f:%.3f", paperId, page, x1, y1, x2, y2);
        byte[] cached = cropCache.get(cacheKey);
        if (cached != null) return cached;

        var rows = db.query("select source_pdf from papers where id=?", (rs, i) -> rs.getBytes(1), paperId);
        if (rows.isEmpty()) throw new IllegalArgumentException("试卷不存在");
        byte[] pdfBytes = rows.getFirst();

        try (var pdf = Loader.loadPDF(pdfBytes)) {
            int idx = Math.max(0, Math.min(pdf.getNumberOfPages() - 1, page - 1));
            PDFRenderer renderer = new PDFRenderer(pdf);
            // 165 DPI 兼顾文字/代码清晰度与响应速度
            BufferedImage full = renderer.renderImageWithDPI(idx, 165, ImageType.RGB);
            int w = full.getWidth();
            int h = full.getHeight();
            int px = Math.max(0, (int) Math.floor(x1 * w));
            int py = Math.max(0, (int) Math.floor(y1 * h));
            int pw = Math.max(16, Math.min(w - px, (int) Math.ceil((x2 - x1) * w)));
            int ph = Math.max(16, Math.min(h - py, (int) Math.ceil((y2 - y1) * h)));
            BufferedImage sub = full.getSubimage(px, py, pw, ph);
            ByteArrayOutputStream baos = new ByteArrayOutputStream();
            ImageIO.write(sub, "png", baos);
            byte[] png = baos.toByteArray();
            cropCache.put(cacheKey, png);
            return png;
        }
    }

    public List<String> parseStringList(String raw) {
        try {
            return json.readValue(raw == null || raw.isBlank() ? "[]" : raw, new TypeReference<>() {});
        } catch (Exception e) {
            return List.of();
        }
    }

    public List<Map<String, Object>> parseRegions(String raw) {
        try {
            return json.readValue(raw == null || raw.isBlank() ? "[]" : raw, new TypeReference<>() {});
        } catch (Exception e) {
            return List.of();
        }
    }
}
