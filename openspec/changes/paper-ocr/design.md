## Context

本地已导入 29 套真实试卷（261 页），`data/ocr/<sha256>/<page>.json` 已缓存全部 261 页的初步提取结果。经体检发现：
1. 混合/伪文字层 PDF（如专项模拟卷二第 1、7 页）图片面积占比 > 35% 且文字层仅含纯题号，需强制走 RapidOCR。
2. 扫描双栏卷中同行选项可能因扫描倾斜导致 y 坐标微偏，需按视觉行聚类排序。
3. 试卷左侧密封线（“密 封 线 内 不 要 答 题”）会干扰题干拼接，需按 x 坐标与关键词过滤。

## Goals / Non-Goals

- **Goals**：
  - 题目作为试卷子实体存在，通过 `(paper_id, sort_order)` 与原卷答题卡槽位 1:1 绑定，杜绝因漏识别导致的后续答案整体错位。
  - 重新识别幂等且安全：已标记为 `REVIEWED`（人工已校对）的题目默认不被自动识别覆盖。
  - 已有学生答卷 `paper_runs` 的历史评分不受重识别影响；学生交卷前 API 绝不返回题目答案与解析。
  - 原卷 PDF 始终保留，学生可查看单题原图或一键切换原卷模式。
- **Non-Goals**：
  - 不接入未经授权的第三方云 OCR 服务。
  - 不在本次变更中实现主观题 AI 自动批改或在线代码运行沙箱。

## Decisions

1. **数据库设计（H2 增量建表）**：
   - `paper_questions`：`id`, `paper_id`, `section_name`, `section_index`, `original_number`, `sort_order` (0-based, unique with `paper_id`), `question_type` (`SINGLE_CHOICE` / `SHORT_ANSWER` / `CASE_ANALYSIS` / `COMPREHENSIVE` / `SUBJECTIVE`), `stem`, `options_json`, `answer`, `analysis`, `points`, `source_page`, `source_regions_json`, `has_image`, `has_code`, `ocr_confidence`, `review_status` (`AUTO_OK` / `NEEDS_REVIEW` / `REVIEWED` / `MISSING`), `raw_ocr_json`, `updated_at`。
   - `paper_ocr_jobs`：`id`, `paper_id`, `status` (`PENDING` / `RUNNING` / `COMPLETED` / `FAILED`), `total_pages`, `done_pages`, `parsed_count`, `review_count`, `error_message`, `started_at`, `finished_at`。
2. **异步任务与并发控制**：
   - 后端使用单线程/双线程有界 `ExecutorService` 执行 Python OCR + 解析子进程，不阻塞 HTTP 线程，防止 CPU/内存过载；任务状态实时更新到 `paper_ocr_jobs`。
3. **原题区域高清裁剪**：
   - 后端使用已有的 PDFBox 3.0.8 提供 `GET /api/papers/{id}/crop?page=1&x1=0&y1=0&x2=1&y2=1` 接口（受登录与发布/管理员权限保护），按需渲染对应区域 PNG，支持前端直接查看原题截图与图表，无需预生成数千张静态图片。
4. **答案安全隔离**：
   - `GET /api/papers/{id}/questions` 对学生端永远将 `answer`、`analysis` 置为 `null`；仅管理员接口 `/api/admin/papers/{id}/questions` 或学生交卷后 `POST /api/papers/{id}/submit` / `GET /api/papers/{id}/last` 返回答案与解析。

## Risks / Trade-offs

- 扫描件 C 语言代码中的符号（`0/O`、`1/l`、`||/11`）存在 OCR 误差风险，系统自动检测代码特征并标记 `has_code=true` 与 `NEEDS_REVIEW`，同时在学生端和校对端提供“查看原题截图”按钮。
- 对于极端扫描模糊或缺失题号的大题，保留槽位并标记 `MISSING`，引导老师在人工校对页对照原图补录或由学生直接切原卷查看。
