"""本地 PDF 文本提取与 RapidOCR 识别引擎。
每行文本保留在原始 PDF 页面中的归一化坐标 (0..1)，并支持伪文字层检测与视觉行排序。
"""
import os, re, hashlib, json, sys, time
from pathlib import Path
from concurrent.futures import ProcessPoolExecutor

os.environ.update(OMP_NUM_THREADS='1', OPENBLAS_NUM_THREADS='1', MKL_NUM_THREADS='1')
import pymupdf as fitz
import numpy as np

engine = None


def recognize(arr):
    global engine
    if engine is None:
        import cv2
        cv2.setNumThreads(1)
        from rapidocr_onnxruntime import RapidOCR
        engine = RapidOCR(
            intra_op_num_threads=2,
            inter_op_num_threads=1,
            det_limit_side_len=1280,
            det_limit_type='max',
            use_cls=False,
            print_verbose=False,
        )
    result, _ = engine(arr, use_cls=False)
    for quad, text, score in result or []:
        xs, ys = zip(*quad)
        yield [min(xs), min(ys), max(xs), max(ys), text, float(score)]


def sort_visual_lines(col_lines):
    """按视觉行聚类排序：y 中心相近的行归为同一行，行内按 x1 从左到右排序。"""
    if not col_lines:
        return []
    # 先按 y 中心粗排
    items = sorted(col_lines, key=lambda l: ((l[1] + l[3]) / 2.0, l[0]))
    rows = []
    for item in items:
        ymid = (item[1] + item[3]) / 2.0
        h = max(0.006, item[3] - item[1])
        placed = False
        # 仅检查最近几行，避免远距离误合并
        for row in reversed(rows[-4:]):
            ref_y = row['y']
            ref_h = row['h']
            tol = max(0.006, min(h, ref_h) * 0.55)
            if abs(ymid - ref_y) <= tol:
                row['items'].append(item)
                # 更新行的平均 y
                row['y'] = sum((it[1] + it[3]) / 2.0 for it in row['items']) / len(row['items'])
                placed = True
                break
        if not placed:
            rows.append({'y': ymid, 'h': h, 'items': [item]})
    rows.sort(key=lambda r: r['y'])
    ordered = []
    for r in rows:
        r['items'].sort(key=lambda it: it[0])
        ordered.extend(r['items'])
    return ordered


def detect_native(lines, page, width, height):
    """判断页面是否拥有完整可信的原生文字层，识别并排除伪文字层。"""
    if page.rotation:
        return False
    text = ''.join(l[4] for l in lines)
    han_cnt = len(re.findall(r'[\u4e00-\u9fa5]', text))
    if len(text) <= 130 or text.count('\ufffd') >= 3 or han_cnt <= 45:
        return False
    # 检测伪文字层：页面大图占比高且文字层中出现较多纯题号或文字量偏少
    page_area = max(1.0, width * height)
    imgs = page.get_image_info()
    img_area = sum(
        max(0.0, (im['bbox'][2] - im['bbox'][0]) * (im['bbox'][3] - im['bbox'][1]))
        for im in imgs
    )
    img_ratio = img_area / page_area
    num_only = sum(1 for l in lines if re.fullmatch(r'\d{1,3}[.．、]?', l[4].strip()))
    if num_only >= 4 and img_ratio > 0.25:
        return False
    if img_ratio > 0.35 and (len(lines) < 25 or len(text) < 350):
        return False
    return True


def collect_images(page, width, height):
    """收集页面上具有内容价值的嵌入式图片归一化坐标框。"""
    boxes = []
    for im in page.get_image_info():
        x1, y1, x2, y2 = im['bbox']
        nw, nh = (x2 - x1) / width, (y2 - y1) / height
        # 过滤极小的图标/线条和覆盖整页的背景扫描底图
        if nw < 0.04 or nh < 0.03:
            continue
        if nw > 0.90 and nh > 0.85:
            continue
        boxes.append([
            round(max(0.0, x1 / width), 4),
            round(max(0.0, y1 / height), 4),
            round(min(1.0, x2 / width), 4),
            round(min(1.0, y2 / height), 4),
        ])
    return boxes


def extract(arg):
    file, dest, index = arg
    with fitz.open(file) as doc:
        page = doc[index]
        width, height = page.rect.width, page.rect.height
        blocks = page.get_text('dict', flags=fitz.TEXTFLAGS_DICT & ~fitz.TEXT_PRESERVE_IMAGES)['blocks']
        lines = []
        for block in blocks:
            for line in block.get('lines', []):
                text = ''.join(s['text'] for s in line['spans']).strip()
                if text:
                    lines.append([*line['bbox'], text, 1.0])
        native = detect_native(lines, page, width, height)
        img_boxes = collect_images(page, width, height)
        twocol = width / height > 1.17
        if not native:
            scale = min(2350 / max(width, height), 1650 / min(width, height))
            pix = page.get_pixmap(matrix=fitz.Matrix(scale, scale), colorspace=fitz.csRGB, alpha=False)
            arr = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width, 3)
            height, width = arr.shape[:2]
            # 忽略扫描件四周大片白边，同时保持归一化坐标相对整页准确
            ink = arr[:, :, 0] < 150
            rows = np.nonzero(ink.sum(axis=1) > width * 0.018)[0]
            top, bottom = (max(0, rows[0] - 22), min(height, rows[-1] + 22)) if len(rows) > 20 else (0, height)
            twocol = twocol or width / max(1, (bottom - top)) > 1.28
            lines = []
            for left, right in ([(0, width // 2), (width // 2, width)] if twocol else [(0, width)]):
                img = arr[top:bottom, left:right, ::-1].copy()
                for x, y, r, b, t, c in recognize(img):
                    lines.append([x + left, y + top, r + left, b + top, t, c])
        cols = [[], []] if twocol else [[]]
        for x, y, r, b, t, c in lines:
            col = int(twocol and x / width > 0.485)
            cols[col].append([round(float(v), 5) for v in (x / width, y / height, r / width, b / height)] + [t, round(c, 3)])
        cols = [sort_visual_lines(c) for c in cols]
        data = {'native': native, 'columns': cols, 'images': img_boxes}
        path = Path(dest) / f'{index + 1}.json'
        path.parent.mkdir(exist_ok=True, parents=True)
        tmp = path.with_suffix('.tmp')
        tmp.write_text(json.dumps(data, ensure_ascii=False), encoding='utf8')
        tmp.replace(path)
        return (path.parent.name[:8], index + 1, native, len(lines))


def digest(file):
    return hashlib.sha256(Path(file).read_bytes()).hexdigest()


def extract_pdf(file, cache_root='data/ocr', workers=3, force=False, progress_cb=None):
    """提取单份 PDF 的所有页面，复用已有缓存（force=True 时强制重跑）。"""
    h = digest(file)
    root = Path(cache_root) / h
    root.mkdir(exist_ok=True, parents=True)
    with fitz.open(file) as doc:
        total = len(doc)
        tasks = []
        done = 0
        for n in range(total):
            jf = root / f'{n + 1}.json'
            if force or not jf.is_file():
                tasks.append((str(file), str(root), n))
            else:
                done += 1
    if progress_cb:
        progress_cb(done, total)
    if tasks:
        if workers <= 1 or len(tasks) == 1:
            for t in tasks:
                extract(t)
                done += 1
                if progress_cb:
                    progress_cb(done, total)
        else:
            with ProcessPoolExecutor(max_workers=workers) as pool:
                for _ in pool.map(extract, tasks):
                    done += 1
                    if progress_cb:
                        progress_cb(done, total)
    return h, total


def batch(files, workers=3, force=False):
    tasks = []
    for file in files:
        root = Path('data/ocr') / digest(file)
        root.mkdir(exist_ok=True, parents=True)
        with fitz.open(file) as doc:
            for n in range(len(doc)):
                if force or not (root / f'{n + 1}.json').is_file():
                    tasks.append((file, str(root), n))
    print('pages to process', len(tasks), flush=True)
    if tasks:
        start = time.time()
        with ProcessPoolExecutor(max_workers=workers) as pool:
            for i, row in enumerate(pool.map(extract, tasks)):
                print(i + 1, round(time.time() - start, 2), *row, flush=True)


if __name__ == '__main__':
    batch(sys.argv[1:], 3)
