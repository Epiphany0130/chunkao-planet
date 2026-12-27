"""试卷 OCR 结构化解析器。
将 data/ocr/<sha256>/<page>.json 按试卷配置切分为严格对齐槽位的题目列表。
"""
import argparse
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import extract

# 左侧密封线/装订线常见单字
MARGIN_NOISE = set('密封线内不要答题装订姓名准考证号考场座位学校班级')

# 页眉页脚过滤模式
HEADER_FOOTER_RE = re.compile(
    r'^(第\s*\d+\s*页|共\s*\d+\s*页|第\s*\d+\s*页\s*/?\s*共\s*\d+\s*页|绝密★启用前|机密★启用前|规范答题|诚信考试|—\s*\d+\s*—|\d+\s*/\s*\d+)$'
)

# 代码与 SQL 特征检测
CODE_RE = re.compile(
    r'(#include|stdio\.h|void\s+\w+|int\s+main|main\s*[\(O0]|printf\s*\(|scanf\s*\(|struct\s+\w+|'
    r'for\s*\(|while\s*\(|switch\s*\(|return\s+\w|SELECT\s+.+\s+FROM|UPDATE\s+\w+\s+SET|'
    r'DELETE\s+FROM|INSERT\s+INTO|CREATE\s+TABLE|\{\s*$|^\s*\})',
    re.IGNORECASE | re.MULTILINE,
)

# 图表/配图提示检测
IMAGE_HINT_RE = re.compile(r'(如图|下图|题\s*\d*\s*图|图\s*\d|如下表|下表|表\s*\d|如图所示|表所示|界面如图|窗体如图|流程图)')

# 大题标题检测
SECTION_CN = ['一', '二', '三', '四', '五', '六']


def parse_written_groups(written: str):
    groups = []
    for line in (written or '').splitlines():
        line = line.strip()
        if not line:
            continue
        parts = re.split(r'[:：]', line)
        if len(parts) == 3:
            groups.append({
                'label': parts[0].strip(),
                'count': int(parts[1]),
                'points': int(parts[2]),
            })
    return groups


def map_question_type(label: str):
    if '单选' in label or '选择' in label:
        return 'SINGLE_CHOICE'
    if '简答' in label:
        return 'SHORT_ANSWER'
    if '案例' in label:
        return 'CASE_ANALYSIS'
    if '综合' in label:
        return 'COMPREHENSIVE'
    return 'SUBJECTIVE'


def is_noise_line(line, twocol):
    x1, y1, x2, y2, text, conf = line
    t = text.strip()
    if not t:
        return True
    # 页眉页脚
    if (y1 > 0.915 or y2 < 0.055) and (HEADER_FOOTER_RE.search(t) or '第' in t and '页' in t or len(t) <= 22 and ('模拟' in t or '试题' in t or '数据库' in t or '规范答题' in t)):
        return True
    if HEADER_FOOTER_RE.match(t):
        return True
    # 左侧密封线噪点
    if not twocol and x2 < 0.105 and len(t) <= 4 and all(ch in MARGIN_NOISE or ch.isspace() for ch in t):
        return True
    if twocol and x2 < 0.06 and len(t) <= 3 and all(ch in MARGIN_NOISE for ch in t):
        return True
    return False


def build_visual_rows(ocr_dir: Path, pages: int):
    """读取全部页的 OCR JSON，做视觉行聚类，输出线性行流与每页图片列表。"""
    rows = []
    page_images = {}
    for p in range(1, pages + 1):
        jf = ocr_dir / f'{p}.json'
        if not jf.is_file():
            continue
        data = json.loads(jf.read_text(encoding='utf8'))
        native = bool(data.get('native', False))
        is_vl = data.get('engine') == 'paddleocr-vl'
        cols = data.get('columns', [])
        twocol = len(cols) > 1
        page_images[p] = data.get('images', [])
        for col_idx, col_lines in enumerate(cols):
            # PaddleOCR-VL 已经输出了精确的阅读顺序，保留原序；旧缓存才需要视觉行排序
            if is_vl:
                for item in col_lines:
                    x1, y1, x2, y2, text, conf = item
                    if not str(text).strip():
                        continue
                    rows.append({
                        'page': p, 'col': col_idx, 'native': native,
                        'x1': x1, 'y1': y1, 'x2': x2, 'y2': y2,
                        'y': (y1 + y2) / 2.0, 'h': max(0.006, y2 - y1),
                        'items': [item], 'text': str(text).rstrip(), 'conf': float(conf),
                    })
                continue
            sorted_lines = extract.sort_visual_lines(col_lines)
            filtered = [l for l in sorted_lines if not is_noise_line(l, twocol)]
            # 聚合视觉同行
            col_rows = []
            for item in filtered:
                x1, y1, x2, y2, text, conf = item
                ymid = (y1 + y2) / 2.0
                h = max(0.006, y2 - y1)
                if col_rows:
                    prev = col_rows[-1]
                    tol = max(0.004, min(h, prev['h']) * 0.42)
                    # 同行合并：y 中心接近，且 x 方向基本不重叠（在右侧）
                    if abs(ymid - prev['y']) <= tol and x1 >= prev['x2'] - 0.015:
                        prev['items'].append(item)
                        prev['x1'] = min(prev['x1'], x1)
                        prev['y1'] = min(prev['y1'], y1)
                        prev['x2'] = max(prev['x2'], x2)
                        prev['y2'] = max(prev['y2'], y2)
                        prev['y'] = (prev['y1'] + prev['y2']) / 2.0
                        continue
                col_rows.append({
                    'page': p,
                    'col': col_idx,
                    'native': native,
                    'x1': x1, 'y1': y1, 'x2': x2, 'y2': y2,
                    'y': ymid, 'h': h,
                    'items': [item],
                })
            for r in col_rows:
                r['items'].sort(key=lambda it: it[0])
                # 拼接同行文本：间距较大时加空格，避免选项粘连
                parts = []
                for idx, it in enumerate(r['items']):
                    if idx > 0:
                        gap = it[0] - r['items'][idx - 1][2]
                        parts.append('  ' if gap > 0.015 else ' ')
                    parts.append(it[4].strip())
                r['text'] = ''.join(parts).strip()
                r['conf'] = sum(it[5] for it in r['items']) / len(r['items'])
                rows.append(r)
    return rows, page_images


def detect_section_heading(text: str, sections):
    """检测某行是否为某个大题的标题，返回对应的 section_idx 或 None。"""
    t = text.strip()
    if len(t) > 75:
        return None
    for idx, sec in enumerate(sections):
        label = sec['label']
        cn = SECTION_CN[idx] if idx < len(SECTION_CN) else ''
        # 如：一、单项选择题 / 二、简答题 / 三、案例分析题 / 四、综合应用题
        if cn and re.match(rf'^{cn}[、\.．\s]', t):
            if any(k in t for k in (label[:2], '选择', '简答', '案例', '综合', '应用', '填空', '编程', '解答')):
                return idx
        # 直接包含完整大题名称且带有题数/分值说明
        if label in t and ('本大题' in t or '每小题' in t or '共' in t or '分' in t or re.match(r'^[一二三四五六]', t)):
            return idx
    return None


def match_question_number(text: str):
    """若行首为题号（如 '1.' '01.' '12、' '3．'），返回 (num, rest_text)，否则 None。"""
    t = text.strip()
    # 排除以括号选项开头的
    if re.match(r'^[A-Da-d][\.\．、\s]', t):
        return None
    m = re.match(r'^0?([1-9]\d?)\s*([\.．、\)\）])\s*(.*)$', t)
    if not m:
        return None
    num = int(m.group(1))
    sep = m.group(2)
    rest = m.group(3)
    # 排除小数如 1.5 或 IP 如 192.168
    if sep == '.' and rest and rest[0].isdigit() and not re.match(r'^\d{4}年', rest):
        return None
    if num > 120:
        return None
    return num, rest


def split_options_from_rows(q_rows):
    """从单选题的若干视觉行中拆分题干和 A/B/C/D 选项。"""
    # 先把所有行按顺序展开为片段或整行文本，识别选项起始位置
    full_lines = [r['text'] for r in q_rows]
    # 去掉第一行开头的题号
    if full_lines:
        m = match_question_number(full_lines[0])
        if m:
            full_lines[0] = m[1]

    # 查找选项标记 A. B. C. D. （兼容小写 c. 及扫描件中选项前沾染的符号）
    opt_pattern = re.compile(r'(?:^|(?<=[\s\u4e00-\u9fa5\)\）\d\'\"\(\-—·;；]))([ABCDc])\s*[\.．、]\s*')

    stem_lines = []
    opts = {'A': [], 'B': [], 'C': [], 'D': []}
    current_opt = None
    found_order = []

    for line in full_lines:
        # 检查该行中所有选项标记
        matches = list(opt_pattern.finditer(line))
        # 过滤误匹配
        valid_matches = []
        for m in matches:
            letter = m.group(1).upper()
            if letter == 'A' and 'A' not in found_order:
                valid_matches.append((m, letter))
                found_order.append('A')
            elif letter in ('B', 'C', 'D') and letter not in found_order:
                if found_order or m.start() == 0:
                    valid_matches.append((m, letter))
                    found_order.append(letter)

        if not valid_matches:
            if current_opt is None:
                stem_lines.append(line)
            else:
                opts[current_opt].append(line)
            continue

        # 本行中第一个选项之前的部分归属题干或上一选项
        prefix = line[:valid_matches[0][0].start()].strip()
        if prefix:
            if current_opt is None:
                stem_lines.append(prefix)
            else:
                opts[current_opt].append(prefix)

        for i, (m, letter) in enumerate(valid_matches):
            start = m.end()
            end = valid_matches[i + 1][0].start() if i + 1 < len(valid_matches) else len(line)
            seg = line[start:end].strip()
            current_opt = letter
            if seg:
                opts[letter].append(seg)

    stem = '\n'.join(l for l in stem_lines if l.strip()).strip()
    options = [' '.join(opts[k]).strip() for k in ('A', 'B', 'C', 'D')]
    return stem, options


def compute_regions(q_rows):
    """按页聚合题目所占的归一化坐标框，收紧上下边距避免切入相邻题目的残影。"""
    by_page = {}
    for r in q_rows:
        p = r['page']
        if p not in by_page:
            by_page[p] = [r['x1'], r['y1'], r['x2'], r['y2']]
        else:
            b = by_page[p]
            b[0] = min(b[0], r['x1'])
            b[1] = min(b[1], r['y1'])
            b[2] = max(b[2], r['x2'])
            b[3] = max(b[3], r['y2'])
    regions = []
    for p in sorted(by_page):
        x1, y1, x2, y2 = by_page[p]
        regions.append({
            'page': p,
            'bbox': [
                round(max(0.0, x1 - 0.018), 4),
                round(max(0.0, y1 - 0.004), 4),
                round(min(1.0, x2 + 0.018), 4),
                round(min(1.0, y2 + 0.005), 4),
            ],
        })
    return regions


def format_stem_markdown(q_rows, strip_leading_num=True):
    """将题目的视觉行重构为整洁的 Markdown（自动识别表格与代码块）。"""
    # 1. 先尝试识别连续的多列对齐表格行（如 Access 字段名 | 数据类型 表）
    out_lines = []
    i = 0
    n = len(q_rows)
    while i < n:
        r = q_rows[i]
        txt = r['text']
        if i == 0 and strip_leading_num:
            m = match_question_number(txt)
            if m:
                txt = m[1]

        # 检查是否进入两列/多列表格区域（同行有 >=2 个明显分隔的片段，且后续多行也有 >=2 列）
        items = r.get('items', [])
        if len(items) >= 2 and not re.match(r'^[ABCD][\.．、]', txt):
            # 统计从 i 开始连续多少行是表格式多列行
            j = i
            table_rows = []
            while j < n:
                it_j = q_rows[j].get('items', [])
                t_j = q_rows[j]['text'].strip()
                if len(it_j) >= 2 and not re.match(r'^[（\(]\d+[）\)]', t_j) and not re.match(r'^[ABCD][\.．、]', t_j):
                    # 按明显水平间隔拆分单元格
                    cells = [it_j[0][4].strip()]
                    for k in range(1, len(it_j)):
                        gap = it_j[k][0] - it_j[k - 1][2]
                        if gap > 0.018:
                            cells.append(it_j[k][4].strip())
                        else:
                            cells[-1] = (cells[-1] + ' ' + it_j[k][4].strip()).strip()
                    if len(cells) >= 2:
                        table_rows.append(cells)
                        j += 1
                        continue
                break
            if len(table_rows) >= 3:
                col_cnt = max(len(row) for row in table_rows)
                if 2 <= col_cnt <= 8:
                    header = table_rows[0] + [''] * (col_cnt - len(table_rows[0]))
                    out_lines.append('')
                    out_lines.append('| ' + ' | '.join(c.replace('|', '\\|') for c in header) + ' |')
                    out_lines.append('| ' + ' | '.join(['---'] * col_cnt) + ' |')
                    for tr in table_rows[1:]:
                        padded = tr + [''] * (col_cnt - len(tr))
                        out_lines.append('| ' + ' | '.join(c.replace('|', '\\|') for c in padded) + ' |')
                    out_lines.append('')
                    i = j
                    continue

        if txt.strip():
            out_lines.append(txt)
        i += 1

    # 确定性 OCR 常见代码笔误轻量清洗（仅修复高置信度固定模式，绝不猜测语义）
    text = '\n'.join(out_lines).strip()
    text = re.sub(r'\bmain[O0]\b', 'main()', text)
    text = re.sub(r'\bvoid\s+([A-Za-z_]\w*)[O0]\b', r'void \1()', text)
    text = re.sub(r'\bextem\b', 'extern', text)
    return text


def has_overlapping_image(regions, page_images):
    for reg in regions:
        p = reg['page']
        rx1, ry1, rx2, ry2 = reg['bbox']
        for ix1, iy1, ix2, iy2 in page_images.get(p, []):
            # 垂直方向有交集或紧贴题目区域下方
            if iy1 <= ry2 + 0.08 and iy2 >= ry1 - 0.02 and ix1 <= rx2 + 0.10 and ix2 >= rx1 - 0.10:
                return True
    return False


def locate_section_questions(sec_rows, expected_count, continuous_offset=0):
    """在指定分区的视觉行中，按严格单调递增约束切分出 expected_count 道题。
    返回字典 {1..expected_count: [row, ...]}。
    """
    # 找出所有候选题号行
    candidates = []
    for idx, r in enumerate(sec_rows):
        m = match_question_number(r['text'])
        if m:
            candidates.append((idx, m[0]))

    # 判断该分区是组内重排编号 (1..expected_count) 还是连续编号 (offset+1..offset+expected_count)
    use_continuous = False
    if continuous_offset > 0:
        nums = {n for _, n in candidates}
        rel_hits = sum(1 for k in range(1, expected_count + 1) if k in nums)
        cont_hits = sum(1 for k in range(continuous_offset + 1, continuous_offset + expected_count + 1) if k in nums)
        if cont_hits > rel_hits:
            use_continuous = True

    anchors = {}  # k (1-based) -> row_idx
    cursor = 0
    for k in range(1, expected_count + 1):
        target = k + continuous_offset if use_continuous else k
        # 先在 cursor 之后寻找 target
        found_idx = None
        for idx, num in candidates:
            if idx < cursor:
                continue
            if num == target:
                found_idx = idx
                break
            # 如果还没找到 target，就已经遇到了 target+1 或 target+2（说明 target 可能被 OCR 漏了），不要越界乱吃
            if num in (target + 1, target + 2) and (found_idx is None):
                # 看 target 在后面 12 行内是否出现（防止微弱错序）
                lookahead = [i2 for i2, n2 in candidates if cursor <= i2 < idx + 8 and n2 == target]
                if lookahead:
                    found_idx = lookahead[0]
                break
        if found_idx is not None:
            anchors[k] = found_idx
            cursor = found_idx + 1

    # 根据已定位的 anchors 切分每个槽位的行区间
    sorted_k = sorted(anchors.keys())
    result = {}
    for pos, k in enumerate(sorted_k):
        start_idx = anchors[k]
        end_idx = anchors[sorted_k[pos + 1]] if pos + 1 < len(sorted_k) else len(sec_rows)
        # 如果中间跳过了一个缺失题号（如 k+1 缺失），限制单题最大行数避免把缺失题全部并入上一题
        if pos + 1 < len(sorted_k) and sorted_k[pos + 1] > k + 1:
            end_idx = min(end_idx, start_idx + 18)
        result[k] = sec_rows[start_idx:end_idx]
    return result


def replace_img_placeholders(text: str, paper_id: int):
    if not text or '@@IMG:' not in text or not paper_id:
        return text
    return re.sub(
        r'@@IMG:(\d+):([\d.]+):([\d.]+):([\d.]+):([\d.]+)@@',
        lambda m: f'\n\n![题目配图](/api/papers/{paper_id}/crop?page={m.group(1)}&x1={m.group(2)}&y1={m.group(3)}&x2={m.group(4)}&y2={m.group(5)})\n\n',
        text,
    )


def parse_paper(ocr_dir: Path, pages: int, choices: int, points: int, written: str, answer_key: str = '', paper_id: int = 0):
    """解析整份试卷，返回结构化题目列表与统计摘要。"""
    rows, page_images = build_visual_rows(ocr_dir, pages)

    sections = []
    if choices > 0:
        sections.append({'label': '单项选择题', 'count': choices, 'points': points, 'type': 'SINGLE_CHOICE'})
    for g in parse_written_groups(written):
        sections.append({
            'label': g['label'],
            'count': g['count'],
            'points': g['points'],
            'type': map_question_type(g['label']),
        })

    # 第一步：定位各大题标题行
    sec_starts = {}
    for idx, r in enumerate(rows):
        sidx = detect_section_heading(r['text'], sections)
        if sidx is not None and sidx not in sec_starts:
            # 保持大题先后顺序
            if all(idx > prev_idx for prev_s, prev_idx in sec_starts.items() if prev_s < sidx):
                sec_starts[sidx] = idx

    # 如果第 0 区（单选题）没找到显式标题，从第 0 行开始
    if 0 not in sec_starts:
        sec_starts[0] = 0

    # 对未检测到显式标题的后续主观题分区，通过“题号回落到 1”自动切分
    for sidx in range(1, len(sections)):
        if sidx in sec_starts:
            continue
        prev_start = sec_starts.get(sidx - 1, 0)
        # 在 prev_start 之后找一个题号=1 且之前已经出现过 >=2 的位置
        seen_ge2 = False
        for idx in range(prev_start + 1, len(rows)):
            m = match_question_number(rows[idx]['text'])
            if m:
                if m[0] >= 2:
                    seen_ge2 = True
                elif m[0] == 1 and seen_ge2:
                    sec_starts[sidx] = idx
                    break

    # 按分区切分题目
    questions = []
    sort_order = 0
    stats = {'total': 0, 'auto_ok': 0, 'needs_review': 0, 'missing': 0}

    for sidx, sec in enumerate(sections):
        start_row = sec_starts.get(sidx)
        # 结束行是下一个已定位分区的起始行，或文末
        next_starts = [sec_starts[j] for j in range(sidx + 1, len(sections)) if j in sec_starts]
        end_row = min(next_starts) if next_starts else len(rows)

        sec_rows = rows[start_row:end_row] if start_row is not None and start_row < end_row else []
        # 跳过标题行本身
        if sec_rows and detect_section_heading(sec_rows[0]['text'], sections) == sidx:
            sec_rows = sec_rows[1:]

        located = locate_section_questions(sec_rows, sec['count'], continuous_offset=sort_order)

        for k in range(1, sec['count'] + 1):
            q_rows = located.get(k, [])
            is_choice = sec['type'] == 'SINGLE_CHOICE'
            ans = ''
            if is_choice and answer_key and sort_order < len(answer_key):
                ans = answer_key[sort_order]

            if not q_rows:
                questions.append({
                    'sectionName': sec['label'],
                    'sectionIndex': sidx,
                    'originalNumber': str(k),
                    'sortOrder': sort_order,
                    'questionType': sec['type'],
                    'stem': '',
                    'options': ['', '', '', ''] if is_choice else [],
                    'answer': ans,
                    'analysis': '',
                    'points': sec['points'],
                    'sourcePage': 1,
                    'sourceRegions': [],
                    'hasImage': False,
                    'hasCode': False,
                    'ocrConfidence': 0.0,
                    'reviewStatus': 'MISSING',
                    'rawLines': [],
                })
                stats['total'] += 1
                stats['missing'] += 1
                sort_order += 1
                continue

            regions = compute_regions(q_rows)
            source_page = regions[0]['page'] if regions else 1
            avg_conf = round(sum(r['conf'] for r in q_rows) / len(q_rows), 3)
            all_native = all(r['native'] for r in q_rows)

            if is_choice:
                stem, options = split_options_from_rows(q_rows)
            else:
                stem = format_stem_markdown(q_rows, strip_leading_num=True)
                options = []
            stem = replace_img_placeholders(stem, paper_id)
            options = [replace_img_placeholders(o, paper_id) for o in options]

            full_txt = stem + '\n' + '\n'.join(options)
            has_code = bool(CODE_RE.search(full_txt))
            has_image = bool(IMAGE_HINT_RE.search(full_txt)) or has_overlapping_image(regions, page_images)

            if len(stem) < 3:
                status = 'MISSING'
                stats['missing'] += 1
            elif is_choice and sum(1 for o in options if o.strip()) < 4:
                status = 'NEEDS_REVIEW'
                stats['needs_review'] += 1
            elif avg_conf < 0.88 or (has_code and not all_native) or has_image:
                status = 'NEEDS_REVIEW'
                stats['needs_review'] += 1
            else:
                status = 'AUTO_OK'
                stats['auto_ok'] += 1

            stats['total'] += 1
            questions.append({
                'sectionName': sec['label'],
                'sectionIndex': sidx,
                'originalNumber': str(k),
                'sortOrder': sort_order,
                'questionType': sec['type'],
                'stem': stem,
                'options': options,
                'answer': ans,
                'analysis': '',
                'points': sec['points'],
                'sourcePage': source_page,
                'sourceRegions': regions,
                'hasImage': has_image,
                'hasCode': has_code,
                'ocrConfidence': avg_conf,
                'reviewStatus': status,
                'rawLines': [r['text'] for r in q_rows],
            })
            sort_order += 1

    return {'stats': stats, 'questions': questions}


def main():
    ap = argparse.ArgumentParser(description='OCR 提取并解析整份试卷为结构化题目 JSON')
    ap.add_argument('--pdf', required=True, help='PDF 文件路径')
    ap.add_argument('--cache-dir', default='data/ocr', help='OCR 缓存根目录')
    ap.add_argument('--choices', type=int, default=50)
    ap.add_argument('--points', type=int, default=2)
    ap.add_argument('--written', default='')
    ap.add_argument('--answer-key', default='')
    ap.add_argument('--paper-id', type=int, default=0)
    ap.add_argument('--engine', default='auto', choices=['auto', 'vl', 'rapid'])
    ap.add_argument('--force', action='store_true', help='强制重新 OCR 识别所有页面')
    ap.add_argument('--workers', type=int, default=2)
    ap.add_argument('--out', required=True, help='输出结构化 JSON 路径')
    args = ap.parse_args()

    def on_progress(done, total):
        print(f'PROGRESS {done} {total}', flush=True)

    use_vl = False
    if args.engine in ('auto', 'vl'):
        try:
            import vl_engine
            import paddleocr  # noqa: F401
            use_vl = True
        except Exception:
            use_vl = False

    if use_vl:
        import vl_engine
        h, total_pages = vl_engine.extract_pdf_vl(
            args.pdf, cache_root=args.cache_dir, force=args.force, progress_cb=on_progress
        )
    else:
        h, total_pages = extract.extract_pdf(
            args.pdf, cache_root=args.cache_dir, workers=args.workers, force=args.force, progress_cb=on_progress
        )
    ocr_dir = Path(args.cache_dir) / h
    result = parse_paper(
        ocr_dir=ocr_dir,
        pages=total_pages,
        choices=args.choices,
        points=args.points,
        written=args.written,
        answer_key=args.answer_key,
        paper_id=args.paper_id,
    )
    result['fingerprint'] = h
    result['pages'] = total_pages
    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(result, ensure_ascii=False), encoding='utf8')
    st = result['stats']
    print(f"DONE total={st['total']} auto_ok={st['auto_ok']} needs_review={st['needs_review']} missing={st['missing']}", flush=True)


if __name__ == '__main__':
    main()
