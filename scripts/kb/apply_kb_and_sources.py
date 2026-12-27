#!/usr/bin/env python3
"""
将本地权威知识库（data/kb/knowledge_base.json）与原卷标准答案批量同步到春考星球数据库：
1. 客观题：原卷自带 answerKey -> 标注 answerSource = "STANDARD"；无原卷答案但已有 AI 答案 -> 标注 "AI"。
2. 主观题（Access / 组装与维护）：严格匹配知识库 -> 直接采用文档原话入库，标注 answerSource = "KB"；
   未命中知识库但已有 AI 答案 -> 标注 answerSource = "AI"。
"""
import http.cookiejar
import json
import os
import sys
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from match_kb import load_kb, match_question_multi

BASE = os.environ.get("PLANET_BASE", "http://127.0.0.1:18080")


def make_client():
    pw = os.environ.get("PLANET_ADMIN_PW", "")
    if not pw:
        raise RuntimeError("Missing PLANET_ADMIN_PW env var")
    cj = http.cookiejar.CookieJar()
    opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cj))

    def req(method, path, body=None):
        data = json.dumps(body, ensure_ascii=False).encode("utf-8") if body is not None else None
        headers = {"Content-Type": "application/json"} if body is not None else {}
        r = urllib.request.Request(BASE + path, data=data, headers=headers, method=method)
        with opener.open(r, timeout=30) as resp:
            raw = resp.read().decode("utf-8")
            return json.loads(raw) if raw else None

    req("POST", "/api/login", {"name": "planet_admin", "password": pw})
    return req


def format_kb_answer(matches):
    if len(matches) == 1:
        return matches[0][0]["answer"]
    blocks = []
    for idx, (item, _) in enumerate(matches, 1):
        blocks.append(f"**（{idx}）{item['question']}**\n{item['answer']}")
    return "\n\n".join(blocks)


def main():
    kb = load_kb()
    if not kb:
        print("知识库为空，请先运行 build_kb.py")
        sys.exit(1)

    req = make_client()
    papers = req("GET", "/api/admin/papers")
    kb_hits_total = 0
    std_marked_total = 0
    ai_marked_total = 0

    for p in papers:
        pid = p["id"]
        choices = p["choices"]
        key = (p.get("answerKey") or "").strip().upper()
        qs = req("GET", f"/api/admin/papers/{pid}/questions")
        if not qs:
            continue

        p_kb = 0
        p_std = 0
        p_ai = 0
        for q in qs:
            so = q["sortOrder"]
            cur_ans = (q.get("answer") or "").strip()
            cur_src = (q.get("answerSource") or "").strip()
            new_ans = cur_ans
            new_src = cur_src
            changed = False

            if so < choices:
                # 客观题：优先原卷标准答案
                if key and so < len(key) and key[so] in "ABCD":
                    if cur_ans != key[so] or cur_src != "STANDARD":
                        new_ans = key[so]
                        new_src = "STANDARD"
                        changed = True
                        p_std += 1
                elif cur_ans and cur_src not in ("STANDARD", "KB", "AI"):
                    new_src = "AI"
                    changed = True
                    p_ai += 1
            else:
                # 主观题：优先严格匹配权威知识库
                matches = match_question_multi(q.get("stem") or "", kb)
                if matches:
                    kb_ans = format_kb_answer(matches)
                    if cur_ans != kb_ans or cur_src != "KB":
                        new_ans = kb_ans
                        new_src = "KB"
                        changed = True
                        p_kb += 1
                        titles = " + ".join(m["question"] for m, _ in matches)
                        print(f"  [KB 命中] Paper {pid} Q{so+1} -> {titles}")
                elif cur_ans and cur_src not in ("STANDARD", "KB", "AI"):
                    new_src = "AI"
                    changed = True
                    p_ai += 1

            if changed:
                payload = {
                    "sectionName": q["sectionName"],
                    "originalNumber": q["originalNumber"],
                    "questionType": q["questionType"],
                    "stem": q["stem"],
                    "options": q["options"],
                    "answer": new_ans,
                    "analysis": q["analysis"] or "",
                    "answerSource": new_src,
                    "points": q["points"],
                    "reviewStatus": q["reviewStatus"] or "AUTO_OK",
                }
                req("POST", f"/api/admin/papers/{pid}/questions/{q['id']}", payload)

        if p_kb or p_std or p_ai:
            print(f"Paper {pid:2d} ({p['title']}): KB命中={p_kb}, 原卷标准={p_std}, AI标注={p_ai}")
            kb_hits_total += p_kb
            std_marked_total += p_std
            ai_marked_total += p_ai

    print(f"\n汇总：知识库标准答案命中 {kb_hits_total} 题，原卷标准答案标注 {std_marked_total} 题，AI答案标注 {ai_marked_total} 题。")


if __name__ == "__main__":
    main()
