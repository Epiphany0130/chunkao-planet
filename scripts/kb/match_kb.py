#!/usr/bin/env python3
"""
春考星球 · 知识库严格匹配工具
用途：将试卷中的 Access 数据库 / 计算机组装与维护 简答题与案例分析题，
      与本地权威知识库（data/kb/knowledge_base.json）进行精准匹配。
规则：
  - 若命中知识库，严格采用文档原话作为标准答案，并标注 answerSource = "KB"；
  - 绝不误匹配 C 语言编程题或 Photoshop 题。
"""
import json
import re
import sys
from pathlib import Path

KB_PATH = Path("data/kb/knowledge_base.json")

STOP_PREFIXES = (
    "请简述", "简述", "请说明", "说明", "请问", "试述", "请写出", "写出",
    "什么是", "何为", "什么叫", "请问什么是", "请回答", "回答",
    "在access中", "在access2010中", "access中", "access2010中",
)

STOP_CHARS = re.compile(r"[\s，,。\.？\?！!：:；;、“”\"'‘’（）\(\)【】\[\]《》<>·—\-]+")


def normalize(text: str) -> str:
    s = (text or "").lower().strip()
    s = re.sub(r"@@img:[^@]+@@", "", s)
    s = re.sub(r"^\d+[\.\、\)\）]\s*", "", s)
    s = STOP_CHARS.sub("", s)
    for p in STOP_PREFIXES:
        if s.startswith(p) and len(s) > len(p) + 2:
            s = s[len(p):]
    # 去掉末尾常见疑问词
    s = re.sub(r"(有哪些|有哪几种|包括哪些|包含哪几种|是什么|分别是|的作用|的定义|的原理|的步骤|的方法|的特点|的原因及解决方法|原因及解决方法|的原因和解决方法|的故障原因|及解决方法|及其解决方法|具体操作步骤|操作步骤)$", lambda m: m.group(1), s)
    return s


def core_phrase(text: str) -> str:
    """去掉常见提问外壳，提取核心考点词干。"""
    s = normalize(text)
    s = re.sub(r"^(请|试|简要|简单)?(简述|叙述|说明|阐述|列举|写出|回答|解释|分析|谈谈)", "", s)
    s = re.sub(r"(的具体操作步骤|的操作步骤|有哪些|有哪几种|分别是哪些|分别是什么|是什么|吗|呢)$", "", s)
    return s


def bigrams(s: str) -> set:
    if len(s) < 2:
        return {s} if s else set()
    return {s[i:i+2] for i in range(len(s) - 1)}


def is_c_or_ps_question(stem: str) -> bool:
    s = (stem or "").lower()
    if any(k in s for k in ("#include", "printf", "scanf", "int main", "void ", "struct ", "photoshop", "ps中", "图层", "蒙版", "滤镜", "钢笔工具", "魔棒", "通道", "选区", "羽化", "色阶", "曲线", "画笔工具")):
        return True
    return False


def guess_subject(stem: str) -> str:
    s = (stem or "").lower()
    if any(k in s for k in ("access", "数据库", "数据表", "字段", "主键", "外键", "索引", "查询", "窗体", "报表", "控件", "参照完整性", "筛选", "排序", "实体", "关系模型", "输入掩码", "验证规则", "查阅向导", "sql")):
        return "Access 数据库"
    if any(k in s for k in ("cpu", "主板", "内存", "硬盘", "显卡", "电源", "bios", "cmos", "cache", "缓存", "总线", "芯片组", "驱动", "死机", "蓝屏", "黑屏", "重启", "开机", "风扇", "数据恢复", "高格", "分区", "mbr", "easyrecovery", "diskgenius", "winhex", "final", "最小系统", "替换法", "故障", "报警声", "嘟", "机箱", "显示器", "操作系统", "系统软件", "mac地址", "bootmgr", "fan error", "keyboard error", "花屏")):
        return "计算机组装与维护"
    return ""


def load_kb(path: Path = KB_PATH):
    if not path.exists():
        return []
    return json.loads(path.read_text(encoding="utf-8"))


def match_question(stem: str, kb_items: list):
    """返回 (best_item, score) 或 (None, 0.0)。高阈值保证宁缺毋滥，绝不张冠李戴。"""
    if not stem or is_c_or_ps_question(stem):
        return None, 0.0

    subj = guess_subject(stem)
    norm_s = normalize(stem)
    core_s = core_phrase(stem)
    bg_s = bigrams(core_s)
    if len(core_s) < 4:
        return None, 0.0

    best = None
    best_score = 0.0

    for item in kb_items:
        if subj and item["subject"] != subj:
            continue
        q = item["question"]
        norm_q = normalize(q)
        core_q = core_phrase(q)
        if len(core_q) < 3:
            continue

        # 1. 完全一致或强包含
        if core_s == core_q or norm_s == norm_q:
            return item, 1.0

        # 若题干较短（简答题），且知识库问题完整包含于题干中，或题干完整包含于知识库问题中
        if len(core_q) >= 5 and core_q in core_s and len(core_s) <= len(core_q) * 2.2:
            score = 0.88 + 0.1 * (len(core_q) / max(len(core_s), 1))
        elif len(core_s) >= 6 and core_s in core_q and len(core_q) <= len(core_s) * 2.2:
            score = 0.85 + 0.1 * (len(core_s) / max(len(core_q), 1))
        else:
            bg_q = bigrams(core_q)
            inter = len(bg_s & bg_q)
            union = len(bg_s | bg_q)
            jaccard = inter / union if union else 0.0
            # 对长案例题，计算知识库问题对题干的覆盖率
            cov_q = inter / len(bg_q) if bg_q else 0.0
            cov_s = inter / len(bg_s) if bg_s else 0.0
            score = max(jaccard, 0.55 * cov_q + 0.45 * cov_s if min(cov_q, cov_s) >= 0.45 else 0.0)

        # 关键意图词一致性校验：避免把“组成”匹配到“什么是/定义”，或把“作用”匹配到“分类”
        intent_words = ("工作原理", "原理", "定义", "概念", "什么是", "特点", "分类", "作用", "功能", "步骤", "方法", "区别", "联系", "组成", "原则", "规则", "注意事项")
        q_intents = {w for w in intent_words if w in q}
        s_intents = {w for w in intent_words if w in stem}
        if q_intents and s_intents and not (q_intents & s_intents):
            score *= 0.55
        elif s_intents and not q_intents and any(w in s_intents for w in ("组成", "步骤", "特点", "区别", "作用", "原理", "分类")):
            score *= 0.65

        if score > best_score:
            best_score = score
            best = item

    # 严格阈值 >= 0.72 才算命中
    if best and best_score >= 0.72:
        return best, round(best_score, 3)
    return None, round(best_score, 3)


def match_question_multi(stem: str, kb_items: list):
    """支持单题匹配及（1）（2）（3）多小问组合匹配，返回 [(kb_item, score), ...]。"""
    m, sc = match_question(stem, kb_items)
    if m and sc >= 0.80 and not re.search(r"[（\(][12][）\)]|\n\s*[12][\.\、]", stem):
        return [(m, sc)]

    # 尝试按小问拆分匹配
    parts = re.split(r"(?:\n+|(?=[（\(][1-9][）\)]|[①②③④⑤])|[？?]\s*(?=\S))", stem)
    found = []
    seen = set()
    for p in parts:
        p = p.strip()
        if len(p) < 5:
            continue
        pm, psc = match_question(p, kb_items)
        if pm and pm["id"] not in seen:
            seen.add(pm["id"])
            found.append((pm, psc))
    if found:
        return found
    return [(m, sc)] if m else []


if __name__ == "__main__":
    kb = load_kb()
    tests = [
        "简述 CPU 缓存的工作原理。",
        "计算机频繁死机，在进行 BIOS 设置时也会出现死机现象？请分析故障原因及解决方法。",
        "什么是硬盘数据恢复？简述高格原理。",
        "在“图书管理”数据库中建有表对象“books”，现需要筛选出作者为张巍的记录，使用高级筛选/排序写出具体操作步骤。",
        "简述数据库系统的组成。",
        "简述操作查询有哪几种？分别有什么作用？",
    ]
    for t in tests:
        m, sc = match_question(t, kb)
        print(f"\nQ: {t}")
        if m:
            print(f"  MATCH ({sc}) [{m['id']}] {m['question']}")
            print(f"  ANS: {m['answer'][:120]}...")
        else:
            print(f"  NO MATCH (best={sc})")
