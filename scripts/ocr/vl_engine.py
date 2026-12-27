"""PaddleOCR-VL-1.8 (0.9B) 本地 GPU 文档解析引擎适配模块。
模型权重默认存储在 D:\Myself\PaddleOCR-VL\models，不占用 C 盘空间。
"""
import hashlib
import json
import os
import re
from html.parser import HTMLParser
from pathlib import Path

VL_ROOT = Path(os.environ.get('PADDLE_OCR_VL_ROOT', r'D:\Myself\PaddleOCR-VL'))
os.environ.setdefault('PADDLE_PDX_CACHE_HOME', str(VL_ROOT / 'models'))
os.environ.setdefault('PADDLEX_HOME', str(VL_ROOT / 'models'))
os.environ.setdefault('PADDLE_PDX_MODEL_SOURCE', 'BOS')
os.environ.setdefault('PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK', 'True')

_pipeline = None


class _HtmlTableToMd(HTMLParser):
    """将 PaddleOCR-VL 输出的 HTML 表格转为标准 Markdown 表格。"""
    def __init__(self):
        super().__init__()
        self.rows = []
        self._row = None
        self._cell = None

    def handle_starttag(self, tag, attrs):
        t = tag.lower()
        if t == 'tr':
            self._row = []
        elif t in ('td', 'th') and self._row is not None:
            self._cell = []

    def handle_endtag(self, tag):
        t = tag.lower()
        if t in ('td', 'th') and self._cell is not None and self._row is not None:
            self._row.append(' '.join(''.join(self._cell).split()).replace('|', '\\|'))
            self._cell = None
        elif t == 'tr' and self._row is not None:
            if any(c.strip() for c in self._row):
                self.rows.append(self._row)
            self._row = None

    def handle_data(self, data):
        if self._cell is not None:
            self._cell.append(data)

    def to_markdown(self):
        if not self.rows:
            return ''
        cols = max(len(r) for r in self.rows)
        if cols < 2:
            return '\n'.join(r[0] for r in self.rows if r)
        out = []
        head = self.rows[0] + [''] * (cols - len(self.rows[0]))
        out.append('| ' + ' | '.join(head) + ' |')
        out.append('| ' + ' | '.join(['---'] * cols) + ' |')
        for r in self.rows[1:]:
            padded = r + [''] * (cols - len(r))
            out.append('| ' + ' | '.join(padded) + ' |')
        return '\n'.join(out)


def html_table_to_md(html_str: str) -> str:
    p = _HtmlTableToMd()
    p.feed(html_str or '')
    return p.to_markdown()


def get_pipeline():
    global _pipeline
    if _pipeline is None:
        from paddleocr import PaddleOCRVL
        # 关闭无需的矫正/印章/图表子模型，大幅释放 8GB 显存并提升 RTX 4070 推理速度
        _pipeline = PaddleOCRVL(
            use_doc_orientation_classify=False,
            use_doc_unwarping=False,
            use_chart_recognition=False,
            use_seal_recognition=False,
            use_queues=True,
        )
    return _pipeline


def vl_extract_page(pdf_path: str, page_index: int, out_json: Path, dpi: int = 135):
    """使用 PaddleOCR-VL 识别单页扫描 PDF，输出与 parse.py 兼容的高精度 JSON 缓存。"""
    import pymupdf as fitz
    import tempfile

    with fitz.open(pdf_path) as doc:
        page = doc[page_index]
        pix = page.get_pixmap(dpi=dpi, colorspace=fitz.csRGB, alpha=False)
        img_w, img_h = float(pix.width), float(pix.height)
        with tempfile.NamedTemporaryFile(suffix='.png', delete=False) as tf:
            tmp_img = tf.name
        pix.save(tmp_img)

    try:
        pipe = get_pipeline()
        results = list(pipe.predict(tmp_img))
        lines = []
        images = []
        for res in results:
            # PaddleX Result 对象支持 json 属性或字典访问
            raw = res.json if hasattr(res, 'json') else res
            if isinstance(raw, dict) and 'res' in raw:
                raw = raw['res']
            w = float(raw.get('width') or img_w)
            h = float(raw.get('height') or img_h)
            for blk in raw.get('parsing_res_list', []):
                label = str(blk.get('block_label', 'text')).lower()
                if label in ('header', 'footer', 'page_number', 'footnote', 'aside_text', 'seal'):
                    continue
                bbox = blk.get('block_bbox') or [0, 0, w, h]
                nx1 = round(max(0.0, min(1.0, float(bbox[0]) / w)), 4)
                ny1 = round(max(0.0, min(1.0, float(bbox[1]) / h)), 4)
                nx2 = round(max(0.0, min(1.0, float(bbox[2]) / w)), 4)
                ny2 = round(max(0.0, min(1.0, float(bbox[3]) / h)), 4)
                content = str(blk.get('block_content', '') or '').strip()

                if label in ('image', 'figure', 'chart'):
                    images.append([nx1, ny1, nx2, ny2])
                    lines.append([nx1, ny1, nx2, ny2, f'@@IMG:{page_index + 1}:{nx1}:{ny1}:{nx2}:{ny2}@@', 0.99])
                    continue

                if label == 'table':
                    md_tbl = html_table_to_md(content) if '<table' in content.lower() else content
                    if md_tbl.strip():
                        for subline in md_tbl.splitlines():
                            if subline.strip():
                                lines.append([nx1, ny1, nx2, ny2, subline.strip(), 0.98])
                    continue

                if label in ('formula', 'display_formula'):
                    if content:
                        if not content.startswith('$'):
                            content = f'$$\n{content}\n$$'
                        lines.append([nx1, ny1, nx2, ny2, content, 0.98])
                    continue

                # 普通文本 / 标题 / 代码块：按原有换行拆行并保留顺序
                for subline in content.splitlines():
                    s = subline.rstrip()
                    if s.strip():
                        lines.append([nx1, ny1, nx2, ny2, s, 0.98])

        data = {'native': False, 'engine': 'paddleocr-vl', 'columns': [lines], 'images': images}
        out_json.parent.mkdir(parents=True, exist_ok=True)
        tmp = out_json.with_suffix('.tmp')
        tmp.write_text(json.dumps(data, ensure_ascii=False), encoding='utf8')
        tmp.replace(out_json)
        return len(lines)
    finally:
        try:
            os.remove(tmp_img)
        except OSError:
            pass


def extract_pdf_vl(pdf_path: str, cache_root: str = 'data/ocr', force: bool = False, progress_cb=None):
    """智能混合提取：原生文字层页面用 PyMuPDF 极速提取，扫描页用 PaddleOCR-VL GPU 解析。"""
    import pymupdf as fitz
    import extract as base_extract

    h = hashlib.sha256(Path(pdf_path).read_bytes()).hexdigest()
    root = Path(cache_root) / h
    root.mkdir(parents=True, exist_ok=True)

    with fitz.open(pdf_path) as doc:
        total = len(doc)
        done = 0
        for idx in range(total):
            jf = root / f'{idx + 1}.json'
            # 检查是否已有高质量缓存（原生文字层 或 已经是 paddleocr-vl 识别的结果）
            need_run = force or not jf.is_file()
            if not need_run:
                try:
                    existing = json.loads(jf.read_text(encoding='utf8'))
                    if not existing.get('native') and existing.get('engine') != 'paddleocr-vl':
                        need_run = True
                except Exception:
                    need_run = True

            if need_run:
                page = doc[idx]
                width, height = page.rect.width, page.rect.height
                blocks = page.get_text('dict', flags=fitz.TEXTFLAGS_DICT & ~fitz.TEXT_PRESERVE_IMAGES)['blocks']
                native_lines = []
                for b in blocks:
                    for ln in b.get('lines', []):
                        t = ''.join(s['text'] for s in ln['spans']).strip()
                        if t:
                            native_lines.append([*ln['bbox'], t, 1.0])
                if base_extract.detect_native(native_lines, page, width, height):
                    base_extract.extract((pdf_path, str(root), idx))
                else:
                    vl_extract_page(pdf_path, idx, jf)
            done += 1
            if progress_cb:
                progress_cb(done, total)
    return h, total
