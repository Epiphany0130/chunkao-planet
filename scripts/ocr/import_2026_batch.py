#!/usr/bin/env python3
"""
批量导入《2026年联考题汇总》全部 57 份试卷及配套 45 份标准答案 PDF 到春考星球后台（草稿状态）。
规则：
  - 按科目自动配对原卷与标准答案 PDF；
  - 从文字版答案 PDF 自动提取客观题标准答案表与完整参考答案文本；
  - 全部以草稿（published=false）入库，进入 OCR -> AI -> 核验 队列；
  - 输出队列清单到 data/queue_2026.json，供后续自动 OCR 与 AI 解析脚本衔接。
"""
import http.cookiejar
import json
import os
import re
import sys
import urllib.error
import urllib.request
import uuid
from pathlib import Path

import fitz

fitz.TOOLS.mupdf_display_errors(False)

BASE = os.environ.get("PLANET_BASE", "http://127.0.0.1:18080")
SRC_ROOT = Path(r"D:\Myself\My_study\university\@DevCode\chunkao\题库\2026年联考题汇总")

# 目录名 -> (规范系列名, 第几套序号或None)
SERIES_MAP = {
    "2026联合体第一次联考": ("2026 联合体联考", 1),
    "2026联合体第二次联考": ("2026 联合体联考", 2),
    "2026年联合体第三次联考": ("2026 联合体联考", 3),
    "2026年联合体第四次联考": ("2026 联合体联考", 4),
    "2026年联合体第五次联考": ("2026 联合体联考", 5),
    "2026年五岳联盟联考题": ("2026 五岳联盟联考", 1),
    "2026年五岳联盟第二次联考": ("2026 五岳联盟联考", 2),
    "2026年春考东科联考": ("2026 东科联考", None),
    "2026年春考济南一模": ("2026 济南一模", None),
    "2026青岛一模": ("2026 青岛一模", None),
    "2026年青岛二模": ("2026 青岛二模", None),
    "2026青岛定位试题": ("2026 青岛定位考试", None),
    "潍坊二模": ("2026 潍坊二模", None),
    "聊城二模": ("2026 聊城二模", None),
    "职教系统性考试": ("2026 职教系统性期中考试", None),
    "东博金卷": ("2026 东博金卷合集", None),
    "鲁职密卷": ("2026 鲁职密卷合集", None),
}

SUBJ_DEFAULTS = {
    "软件专业理论": {"minutes": 120, "choices": 50, "points": 2, "written": "简答题:6:5\n案例分析题:6:5\n综合应用题:4:10"},
    "数学": {"minutes": 120, "choices": 20, "points": 3, "written": "填空题:5:4\n解答题:5:8"},
    "语文": {"minutes": 120, "choices": 20, "points": 2, "written": "现代文与古诗文阅读:6:5\n应用文与写作:2:25"},
    "英语": {"minutes": 60, "choices": 40, "points": 1, "written": "补全对话与阅读:5:2\n书面表达:1:30"},
}


def make_client():
    pw = os.environ.get("PLANET_ADMIN_PW", "")
    if not pw:
        raise RuntimeError("Missing PLANET_ADMIN_PW")
    cj = http.cookiejar.CookieJar()
    opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cj))

    def req_json(method, path, body=None):
        data = json.dumps(body, ensure_ascii=False).encode("utf-8") if body is not None else None
        headers = {"Content-Type": "application/json"} if body is not None else {}
        r = urllib.request.Request(BASE + path, data=data, headers=headers, method=method)
        with opener.open(r, timeout=60) as resp:
            raw = resp.read().decode("utf-8")
            return json.loads(raw) if raw else None

    def upload_paper(pdf_path: Path, meta: dict, raw_bytes: bytes = None):
        boundary = "----PlanetBoundary" + uuid.uuid4().hex
        pdf_bytes = raw_bytes if raw_bytes is not None else pdf_path.read_bytes()
        meta_bytes = json.dumps(meta, ensure_ascii=False).encode("utf-8")
        parts = [
            f"--{boundary}\r\nContent-Disposition: form-data; name=\"meta\"\r\nContent-Type: application/json; charset=utf-8\r\n\r\n".encode("utf-8"),
            meta_bytes,
            b"\r\n",
            f"--{boundary}\r\nContent-Disposition: form-data; name=\"file\"; filename=\"{pdf_path.name}\"\r\nContent-Type: application/pdf\r\n\r\n".encode("utf-8"),
            pdf_bytes,
            f"\r\n--{boundary}--\r\n".encode("utf-8"),
        ]
        body = b"".join(parts)
        headers = {
            "Content-Type": f"multipart/form-data; boundary={boundary}",
            "X-Planet-Upload": "1",
        }
        r = urllib.request.Request(BASE + "/api/admin/papers", data=body, headers=headers, method="POST")
        with opener.open(r, timeout=120) as resp:
            return resp.status

    req_json("POST", "/api/login", {"name": "planet_admin", "password": pw})
    return req_json, upload_paper


def extract_answer_from_pdf(ans_path: Path, expected_choices: int):
    """从文字版标准答案 PDF 中提取完整参考文本和客观题标准答案串。"""
    doc = fitz.open(str(ans_path))
    pages_txt = [pg.get_text("text") for pg in doc]
    doc.close()
    full_text = "\n".join(pages_txt).strip()
    if len(full_text) < 80:
        return "", ""

    # 策略1：表格形式（题号 1..10 / 答案 A..D）
    lines = [ln.strip() for ln in full_text.splitlines() if ln.strip()]
    answers_by_num = {}
    i = 0
    while i < len(lines):
        if lines[i] == "题号":
            nums = []
            j = i + 1
            while j < len(lines) and re.fullmatch(r"\d{1,2}", lines[j]):
                nums.append(int(lines[j]))
                j += 1
            if nums and j < len(lines) and lines[j] == "答案":
                k = j + 1
                vals = []
                while k < len(lines) and len(vals) < len(nums) and re.fullmatch(r"[A-Da-d](/[A-Da-d])?", lines[k]):
                    vals.append(lines[k][0].upper())
                    k += 1
                if len(vals) == len(nums):
                    for n, v in zip(nums, vals):
                        answers_by_num[n] = v
                    i = k
                    continue
        i += 1

    # 策略2：行内 "1.A" / "1．B" / "1、C" 形式
    if len(answers_by_num) < expected_choices:
        for m in re.finditer(r"(?:^|[\s，,；;])(\d{1,2})\s*[\.．、\)]\s*([A-D])(?![A-Za-z])", full_text):
            n = int(m.group(1))
            if 1 <= n <= expected_choices and n not in answers_by_num:
                answers_by_num[n] = m.group(2)

    key = ""
    if expected_choices > 0 and all(n in answers_by_num for n in range(1, expected_choices + 1)):
        key = "".join(answers_by_num[n] for n in range(1, expected_choices + 1))

    ref = full_text[:95000]
    return key, ref


def detect_subject(rel: str) -> str:
    for k, s in [("软件", "软件专业理论"), ("语文", "语文"), ("数学", "数学"), ("英语", "英语")]:
        if k in rel:
            return s
    return "软件专业理论"


def build_title(dir_name: str, subj: str) -> str:
    series, idx = SERIES_MAP.get(dir_name, (dir_name, None))
    short_subj = "软件" if subj == "软件专业理论" else subj
    if idx is not None:
        return f"{series}（{short_subj}） · 第 {idx} 套"
    return f"{series}（{short_subj}）"


def main():
    req_json, upload_paper = make_client()

    all_pdfs = sorted(SRC_ROOT.rglob("*.pdf"))
    exams = []
    answers = []
    for p in all_pdfs:
        rel = str(p.relative_to(SRC_ROOT))
        is_ans = any(k in p.name for k in ("答案", "解析", "评分")) or "答案" in str(p.parent)
        info = {"path": p, "rel": rel, "dir": rel.split("\\")[0], "subj": detect_subject(rel)}
        if is_ans:
            answers.append(info)
        else:
            exams.append(info)

    imported = 0
    skipped = 0
    failed = 0
    queue_records = []

    for e in exams:
        p = e["path"]
        subj = e["subj"]
        title = build_title(e["dir"], subj)
        cfg = dict(SUBJ_DEFAULTS[subj])

        # 配对答案 PDF
        matched_ans = [a for a in answers if a["dir"] == e["dir"] and a["subj"] == subj]
        ans_path = matched_ans[0]["path"] if matched_ans else None
        key = ""
        ref = ""
        if ans_path:
            key, ref = extract_answer_from_pdf(ans_path, cfg["choices"])

        doc = fitz.open(str(p))
        pages = len(doc)
        chars = sum(len(pg.get_text("text").strip()) for pg in doc)
        doc.close()
        is_native = chars > pages * 180

        meta = {
            "title": title,
            "year": 2026,
            "subject": subj,
            "minutes": cfg["minutes"],
            "choices": cfg["choices"],
            "points": cfg["points"],
            "written": cfg["written"],
            "answerKey": key,
            "reference": ref,
        }

        status = "IMPORTED"
        try:
            upload_paper(p, meta)
            imported += 1
        except urllib.error.HTTPError as ex:
            if ex.code == 409:
                skipped += 1
                status = "EXISTS"
            elif ex.code == 400:
                # 部分扫描 PDF 存在损坏的 xref，内存级无损修复后重试（不改原文件）
                try:
                    d_fix = fitz.open(str(p))
                    clean_bytes = d_fix.tobytes(garbage=3, deflate=True)
                    d_fix.close()
                    upload_paper(p, meta, raw_bytes=clean_bytes)
                    imported += 1
                    status = "IMPORTED_REPAIRED"
                except urllib.error.HTTPError as ex2:
                    if ex2.code == 409:
                        skipped += 1
                        status = "EXISTS"
                    else:
                        failed += 1
                        status = f"ERR_{ex2.code}"
                        print(f"  [FAIL {ex2.code}] {title} ({e['rel']})")
            else:
                failed += 1
                status = f"ERR_{ex.code}"
                print(f"  [FAIL {ex.code}] {title} ({e['rel']})")

        queue_records.append({
            "title": title,
            "subject": subj,
            "examPath": str(p),
            "answerPath": str(ans_path) if ans_path else "",
            "pages": pages,
            "native": is_native,
            "hasKey": bool(key),
            "hasRef": bool(ref),
            "importStatus": status,
        })

    # 拉取最新试卷列表，把 paperId 填进队列清单
    papers = req_json("GET", "/api/admin/papers")
    by_title = {(x["year"], x["title"], x["subject"]): x["id"] for x in papers}
    for rec in queue_records:
        rec["paperId"] = by_title.get((2026, rec["title"], rec["subject"]))

    out_path = Path("data/queue_2026.json")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(queue_records, ensure_ascii=False, indent=2), encoding="utf-8")

    with_key = sum(1 for r in queue_records if r["hasKey"])
    with_ref = sum(1 for r in queue_records if r["hasRef"])
    native_cnt = sum(1 for r in queue_records if r["native"])
    scan_cnt = sum(1 for r in queue_records if not r["native"])
    print(f"\n导入完成：新入库 {imported} 套，已存在跳过 {skipped} 套，失败 {failed} 套")
    print(f"自动提取标准客观题答案：{with_key} 套，自动提取参考答案文本：{with_ref} 套")
    print(f"队列分类：文字版秒提 {native_cnt} 套，扫描版 GPU OCR {scan_cnt} 套 -> {out_path}")


if __name__ == "__main__":
    main()
