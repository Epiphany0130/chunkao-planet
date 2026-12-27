package cn.chunkao;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import jakarta.servlet.http.HttpServletRequest;
import org.springframework.http.CacheControl;
import org.springframework.http.MediaType;
import org.springframework.http.ResponseEntity;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.jdbc.core.RowMapper;
import org.springframework.web.bind.annotation.*;
import org.springframework.web.server.ResponseStatusException;

import java.io.IOException;
import java.util.*;
import java.util.concurrent.TimeUnit;

import static cn.chunkao.StudentApi.user;
import static org.springframework.http.HttpStatus.*;

/**
 * 试卷结构化题目、原题区域截图及后台 OCR 校对接口。
 */
@RestController
@RequestMapping("/api")
public class PaperQuestionApi {
    private final JdbcTemplate db;
    private final PaperOcrService ocr;
    private final ObjectMapper json;

    public PaperQuestionApi(JdbcTemplate db, PaperOcrService ocr, ObjectMapper json) {
        this.db = db;
        this.ocr = ocr;
        this.json = json;
    }

    public record QuestionView(
        long id, long paperId, String sectionName, int sectionIndex, String originalNumber,
        int sortOrder, String questionType, String stem, List<String> options,
        String answer, String analysis, String answerSource, int points, int sourcePage,
        List<Map<String, Object>> sourceRegions, boolean hasImage, boolean hasCode,
        double ocrConfidence, String reviewStatus
    ) {}

    public record SolutionItem(int sortOrder, String answer, String analysis, String answerSource) {}

    public record EditQuestionReq(
        String sectionName, String originalNumber, String questionType, String stem,
        List<String> options, String answer, String analysis, String answerSource, int points, String reviewStatus
    ) {}

    public record StartOcrReq(boolean force) {}

    private boolean isAdmin(long uid) {
        return Boolean.TRUE.equals(db.queryForObject("select is_admin from students where id=?", Boolean.class, uid));
    }

    private long requireAdmin(HttpServletRequest req) {
        long uid = user(req);
        if (!isAdmin(uid)) throw new ResponseStatusException(FORBIDDEN);
        return uid;
    }

    private void requirePaperReadable(long paperId, long uid) {
        var rows = db.queryForList(
            "select id from papers where id=? and (published or exists(select 1 from students where id=? and is_admin))",
            Long.class, paperId, uid
        );
        if (rows.isEmpty()) throw new ResponseStatusException(NOT_FOUND);
    }

    private RowMapper<QuestionView> rowMapper(boolean includeSecrets) {
        return (rs, i) -> new QuestionView(
            rs.getLong("id"),
            rs.getLong("paper_id"),
            rs.getString("section_name"),
            rs.getInt("section_index"),
            rs.getString("original_number"),
            rs.getInt("sort_order"),
            rs.getString("question_type"),
            rs.getString("stem"),
            ocr.parseStringList(rs.getString("options_json")),
            includeSecrets ? rs.getString("answer") : null,
            includeSecrets ? rs.getString("analysis") : null,
            includeSecrets ? rs.getString("answer_source") : null,
            rs.getInt("points"),
            rs.getInt("source_page"),
            ocr.parseRegions(rs.getString("source_regions_json")),
            rs.getBoolean("has_image"),
            rs.getBoolean("has_code"),
            rs.getDouble("ocr_confidence"),
            rs.getString("review_status")
        );
    }

    /** 学生端获取已发布试卷的结构化题目（绝不提前泄露答案与解析）。 */
    @GetMapping("/papers/{id}/questions")
    public List<QuestionView> studentQuestions(HttpServletRequest req, @PathVariable long id) {
        long uid = user(req);
        requirePaperReadable(id, uid);
        return db.query(
            "select * from paper_questions where paper_id=? order by sort_order",
            rowMapper(false), id
        );
    }

    /** 学生交卷后（或管理员）获取每道题的答案与解析。 */
    @GetMapping("/papers/{id}/solutions")
    public List<SolutionItem> solutions(HttpServletRequest req, @PathVariable long id) {
        long uid = user(req);
        requirePaperReadable(id, uid);
        if (!isAdmin(uid)) {
            Integer submitted = db.queryForObject(
                "select count(*) from paper_runs where student=? and paper=?",
                Integer.class, uid, id
            );
            if (submitted == null || submitted == 0) {
                throw new ResponseStatusException(FORBIDDEN);
            }
        }
        return db.query(
            "select sort_order, answer, analysis, answer_source from paper_questions where paper_id=? order by sort_order",
            (rs, i) -> new SolutionItem(
                rs.getInt("sort_order"),
                rs.getString("answer"),
                rs.getString("analysis"),
                rs.getString("answer_source")
            ),
            id
        );
    }

    /** 原题区域高清截图接口（受登录与发布/管理员权限保护）。 */
    @GetMapping("/papers/{id}/crop")
    public ResponseEntity<byte[]> crop(
        HttpServletRequest req,
        @PathVariable long id,
        @RequestParam(defaultValue = "1") int page,
        @RequestParam(defaultValue = "0") double x1,
        @RequestParam(defaultValue = "0") double y1,
        @RequestParam(defaultValue = "1") double x2,
        @RequestParam(defaultValue = "1") double y2
    ) throws IOException {
        long uid = user(req);
        requirePaperReadable(id, uid);
        byte[] png = ocr.cropRegion(id, page, x1, y1, x2, y2);
        return ResponseEntity.ok()
            .cacheControl(CacheControl.maxAge(10, TimeUnit.MINUTES).cachePrivate())
            .contentType(MediaType.IMAGE_PNG)
            .body(png);
    }

    /** 管理后台：获取全部试卷的 OCR 摘要与最新任务进度。 */
    @GetMapping("/admin/papers/ocr-summary")
    public Map<Long, PaperOcrService.Summary> ocrSummary(HttpServletRequest req) {
        requireAdmin(req);
        return ocr.summaries();
    }

    /** 管理后台：触发单份试卷的异步 OCR 与题目切分任务。 */
    @PostMapping(value = "/admin/papers/{id}/ocr", consumes = "application/json")
    public PaperOcrService.JobStatus triggerOcr(
        HttpServletRequest req, @PathVariable long id, @RequestBody(required = false) StartOcrReq body
    ) {
        requireAdmin(req);
        boolean force = body != null && body.force();
        try {
            return ocr.startJob(id, force);
        } catch (IllegalArgumentException e) {
            throw new ResponseStatusException(NOT_FOUND);
        }
    }

    /** 管理后台：批量为尚未数字化的试卷启动 OCR 解析入库（复用本地缓存）。 */
    @PostMapping(value = "/admin/papers/ocr-all", consumes = "application/json")
    public List<PaperOcrService.JobStatus> triggerOcrAll(HttpServletRequest req, @RequestBody(required = false) StartOcrReq body) {
        requireAdmin(req);
        boolean force = body != null && body.force();
        List<Long> paperIds = db.queryForList("select id from papers order by id", Long.class);
        Map<Long, PaperOcrService.Summary> existing = ocr.summaries();
        List<PaperOcrService.JobStatus> jobs = new ArrayList<>();
        for (Long pid : paperIds) {
            PaperOcrService.Summary s = existing.get(pid);
            if (force || s == null || s.totalQuestions() == 0) {
                jobs.add(ocr.startJob(pid, force));
            }
        }
        return jobs;
    }

    /** 管理后台：查询单份试卷最新 OCR 任务状态。 */
    @GetMapping("/admin/papers/{id}/ocr")
    public PaperOcrService.JobStatus jobStatus(HttpServletRequest req, @PathVariable long id) {
        requireAdmin(req);
        return ocr.latestJob(id);
    }

    /** 管理后台：获取试卷全部结构化题目（含答案与解析，供人工校对）。 */
    @GetMapping("/admin/papers/{id}/questions")
    public List<QuestionView> adminQuestions(HttpServletRequest req, @PathVariable long id) {
        requireAdmin(req);
        if (db.queryForList("select id from papers where id=?", Long.class, id).isEmpty()) {
            throw new ResponseStatusException(NOT_FOUND);
        }
        return db.query(
            "select * from paper_questions where paper_id=? order by sort_order",
            rowMapper(true), id
        );
    }

    /** 管理后台：保存单题人工校对内容。 */
    @PostMapping(value = "/admin/papers/{id}/questions/{qid}", consumes = "application/json")
    public QuestionView updateQuestion(
        HttpServletRequest req, @PathVariable long id, @PathVariable long qid, @RequestBody EditQuestionReq body
    ) throws IOException {
        requireAdmin(req);
        if (body == null || body.stem() == null || body.points() < 0 || body.points() > 100) {
            throw new ResponseStatusException(BAD_REQUEST);
        }
        String status = body.reviewStatus();
        if (!List.of("AUTO_OK", "NEEDS_REVIEW", "REVIEWED", "MISSING").contains(status)) {
            status = "REVIEWED";
        }
        String optionsJson = json.writeValueAsString(body.options() == null ? List.of() : body.options());
        String answerSource = body.answerSource();
        if (answerSource != null && !List.of("STANDARD", "KB", "AI", "").contains(answerSource)) {
            answerSource = "";
        }
        int updated;
        if (answerSource != null) {
            updated = db.update("""
                update paper_questions
                set section_name=?, original_number=?, question_type=?, stem=?, options_json=?,
                    answer=?, analysis=?, answer_source=?, points=?, review_status=?, updated_at=current_timestamp
                where id=? and paper_id=?
                """,
                body.sectionName() == null ? "" : body.sectionName().strip(),
                body.originalNumber() == null ? "" : body.originalNumber().strip(),
                body.questionType() == null ? "SINGLE_CHOICE" : body.questionType(),
                body.stem(),
                optionsJson,
                body.answer() == null ? "" : body.answer().strip(),
                body.analysis() == null ? "" : body.analysis(),
                answerSource,
                body.points(),
                status,
                qid, id
            );
        } else {
            updated = db.update("""
                update paper_questions
                set section_name=?, original_number=?, question_type=?, stem=?, options_json=?,
                    answer=?, analysis=?, points=?, review_status=?, updated_at=current_timestamp
                where id=? and paper_id=?
                """,
                body.sectionName() == null ? "" : body.sectionName().strip(),
                body.originalNumber() == null ? "" : body.originalNumber().strip(),
                body.questionType() == null ? "SINGLE_CHOICE" : body.questionType(),
                body.stem(),
                optionsJson,
                body.answer() == null ? "" : body.answer().strip(),
                body.analysis() == null ? "" : body.analysis(),
                body.points(),
                status,
                qid, id
            );
        }
        if (updated == 0) throw new ResponseStatusException(NOT_FOUND);
        return db.queryForObject("select * from paper_questions where id=?", rowMapper(true), qid);
    }

    /** 管理后台：从原始 OCR 快照恢复单题内容。 */
    @PostMapping(value = "/admin/papers/{id}/questions/{qid}/restore", consumes = "application/json")
    public QuestionView restoreQuestion(HttpServletRequest req, @PathVariable long id, @PathVariable long qid) throws IOException {
        requireAdmin(req);
        var list = db.queryForList("select raw_ocr_json from paper_questions where id=? and paper_id=?", String.class, qid, id);
        if (list.isEmpty()) throw new ResponseStatusException(NOT_FOUND);
        String raw = list.getFirst();
        if (raw == null || raw.isBlank() || raw.equals("{}")) {
            throw new ResponseStatusException(BAD_REQUEST);
        }
        JsonNode q = json.readTree(raw);
        db.update("""
            update paper_questions
            set section_name=?, original_number=?, question_type=?, stem=?, options_json=?,
                answer=?, analysis=?, points=?, review_status=?, updated_at=current_timestamp
            where id=? and paper_id=?
            """,
            q.path("sectionName").asText("单项选择题"),
            q.path("originalNumber").asText("1"),
            q.path("questionType").asText("SINGLE_CHOICE"),
            q.path("stem").asText(""),
            json.writeValueAsString(q.path("options")),
            q.path("answer").asText(""),
            q.path("analysis").asText(""),
            q.path("points").asInt(2),
            q.path("reviewStatus").asText("NEEDS_REVIEW"),
            qid, id
        );
        return db.queryForObject("select * from paper_questions where id=?", rowMapper(true), qid);
    }
}
