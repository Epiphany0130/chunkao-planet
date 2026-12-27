#!/usr/bin/env python3
"""
从用户提供的《Access 理论简答》和《组装与维护》两份权威教学提纲 PDF 构建结构化本地知识库。
输出目录：data/kb/（已加入 .gitignore，不会提交私人教学资料到 Git 仓库）。
"""
import json
import os
import re
import sys
from pathlib import Path

import fitz


def clean_join(lines):
    """智能拼接 PDF 折行文本，保留段落与分点换行。"""
    if not lines:
        return ""
    out = []
    for raw in lines:
        s = raw.strip()
        if not s:
            continue
        # 新段落 / 编号 / 项目符号 / 原因 / 解决 / 区别 等保持独立行
        if not out:
            out.append(s)
        elif re.match(
            r"^(?:\d+[\.\、\)]|[（(]\d+[）)]|[①②③④⑤⑥⑦⑧⑨⑩]|[-•▪]|原因[:：]|解决[:：]|答[:：]|注意[:：]|步骤[:：]|方法[一二三四五1-9]?[:：]|特点[:：]|区别[:：]|联系[:：]|分类[:：]|作用[:：]|功能[:：]|组成[:：])",
            s,
        ):
            out.append(s)
        elif re.search(r"[。！？：；;]$", out[-1]):
            out.append(s)
        else:
            # 接续上一行的折行
            prev = out[-1]
            if re.search(r"[A-Za-z0-9]$", prev) and re.match(r"^[A-Za-z0-9]", s):
                out[-1] = prev + " " + s
            else:
                out[-1] = prev + s
    return "\n".join(out).strip()


def is_header_or_footer(txt, y0, page_height, font=""):
    s = txt.strip()
    if not s:
        return True
    if "DengXian" in font and re.fullmatch(r"(页\s*)?\d+", s):
        return True
    if y0 < 75 or y0 > page_height - 55:
        if any(k in s for k in ("谷煜奇", "组装与维护", "Access 理论简答")) or re.fullmatch(
            r"(页\s*)?\d+", s
        ):
            return True
    if s in ("Access 理论简答 | 谷煜奇", "组装与维护 | 谷"):
        return True
    if re.fullmatch(r"页\s*\d+", s):
        return True
    return False


def parse_access_pdf(pdf_path: str):
    doc = fitz.open(pdf_path)
    items = []
    section = "简答题"
    cur_q = None
    cur_ans_lines = []
    cur_page = 4

    def flush():
        nonlocal cur_q, cur_ans_lines
        if cur_q:
            ans = clean_join(cur_ans_lines)
            if ans:
                q_clean = re.sub(r"^\d+[\.\、]\s*", "", cur_q).strip()
                items.append(
                    {
                        "id": f"access_{len(items)+1:03d}",
                        "subject": "Access 数据库",
                        "category": section,
                        "question": q_clean,
                        "answer": ans,
                        "sourcePage": cur_page,
                        "sourceDoc": "Access 理论简答（谷煜奇）",
                    }
                )
        cur_q = None
        cur_ans_lines = []

    # 正文从第 4 页开始（索引 3）
    for pno in range(3, len(doc)):
        page = doc[pno]
        ph = page.rect.height
        for b in page.get_text("dict")["blocks"]:
            if b["type"] != 0:
                continue
            for line in b["lines"]:
                txt = "".join(sp["text"] for sp in line["spans"]).strip()
                y0 = line["bbox"][1]
                first = line["spans"][0]
                sz = round(first["size"], 1)
                font = first["font"]
                if is_header_or_footer(txt, y0, ph, font):
                    continue

                # 大章节标题（简答题 / 理论操作）
                if sz >= 13.5 and ("SimHei" in font or "YaHei" in font):
                    if txt in ("简答题", "理论操作"):
                        flush()
                        section = txt
                        continue

                # 题目标题行：在 Access PDF 中，题目固定以 "数字." 开头（不会是 "1）" 步骤项）
                is_q_start = ("SimSun" not in font) and sz >= 10.0 and bool(re.match(r"^\d+\.\s*\S", txt))
                is_step_line = bool(re.match(r"^\d+[）\)]|^[（\(]\d+[）\)]|^[①②③④⑤⑥⑦⑧⑨⑩]", txt))
                if is_q_start:
                    flush()
                    cur_q = txt
                    cur_page = pno + 1
                elif cur_q is not None and ("SimSun" not in font) and not is_step_line and not cur_ans_lines and len(cur_q) < 40 and not re.search(r"[。？?]$", cur_q):
                    # 多行题干续行
                    cur_q = cur_q + txt
                elif cur_q is not None:
                    cur_ans_lines.append(txt)

    flush()
    return items


def parse_hardware_pdf(pdf_path: str):
    doc = fitz.open(pdf_path)
    items = []
    section = "简答题"
    cur_q = None
    cur_ans_lines = []
    cur_page = 7

    def flush():
        nonlocal cur_q, cur_ans_lines
        if cur_q:
            ans = clean_join(cur_ans_lines)
            if ans:
                items.append(
                    {
                        "id": f"hw_{len(items)+1:03d}",
                        "subject": "计算机组装与维护",
                        "category": section,
                        "question": cur_q.strip(),
                        "answer": ans,
                        "sourcePage": cur_page,
                        "sourceDoc": "组装与维护知识点汇总（谷煜奇）",
                    }
                )
        cur_q = None
        cur_ans_lines = []

    # 正文从第 7 页开始（索引 6），到“选择题知识点汇总”结束
    stop = False
    for pno in range(6, len(doc)):
        if stop:
            break
        page = doc[pno]
        ph = page.rect.height
        for b in page.get_text("dict")["blocks"]:
            if b["type"] != 0:
                continue
            for line in b["lines"]:
                txt = "".join(sp["text"] for sp in line["spans"]).strip()
                y0 = line["bbox"][1]
                first = line["spans"][0]
                sz = round(first["size"], 1)
                font = first["font"]
                if is_header_or_footer(txt, y0, ph, font):
                    continue

                if sz >= 11.5 and ("YaHei" in font or "SimHei" in font):
                    if txt == "选择题知识点汇总":
                        flush()
                        stop = True
                        break
                    if txt in ("简答题", "案例题"):
                        flush()
                        section = txt
                        continue

                # 题干字体为 MicrosoftYaHeiLight 或 Arial-BoldMT（size ~10.6），而答案正文是 SimSun 或 9.3pt ArialMT
                is_q_font = (
                    ("YaHei" in font or "Bold" in font)
                    and sz >= 10.2
                    and ("SimSun" not in font)
                )
                if is_q_font:
                    if cur_q is not None and not cur_ans_lines:
                        # 题干折行
                        cur_q = cur_q + txt
                    else:
                        flush()
                        cur_q = txt
                        cur_page = pno + 1
                elif cur_q is not None:
                    cur_ans_lines.append(txt)

    flush()
    return items


def main():
    if len(sys.argv) < 3:
        print("Usage: build_kb.py <access_pdf> <hardware_pdf> [out_dir]")
        sys.exit(1)
    access_pdf = sys.argv[1]
    hardware_pdf = sys.argv[2]
    out_dir = Path(sys.argv[3] if len(sys.argv) > 3 else "data/kb")
    out_dir.mkdir(parents=True, exist_ok=True)

    access_items = parse_access_pdf(access_pdf)
    hw_items = parse_hardware_pdf(hardware_pdf)

    (out_dir / "access_qa.json").write_text(
        json.dumps(access_items, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    (out_dir / "hardware_qa.json").write_text(
        json.dumps(hw_items, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    all_items = access_items + hw_items
    (out_dir / "knowledge_base.json").write_text(
        json.dumps(all_items, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    print(f"Access 知识库条数: {len(access_items)}")
    print(f"组装与维护知识库条数: {len(hw_items)} (简答={sum(1 for x in hw_items if x['category']=='简答题')}, 案例={sum(1 for x in hw_items if x['category']=='案例题')})")
    print(f"总计: {len(all_items)} 条 -> {out_dir / 'knowledge_base.json'}")

    # 打印抽样核验：CPU缓存的工作原理
    for item in hw_items:
        if "缓存" in item["question"] or "死机" in item["question"] and "BIOS" in item["question"]:
            print("\n--- 抽样核验 ---")
            print(f"[{item['id']}] {item['question']}")
            print(item["answer"])


if __name__ == "__main__":
    main()
