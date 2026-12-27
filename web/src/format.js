/**
 * Markdown + KaTeX 数学公式 + C/SQL 代码高亮安全渲染引擎。
 */
import { Marked } from 'marked'
import katex from 'katex'
import 'katex/dist/katex.min.css'

const CODE_LINE_RE = /^\s*(#include|#define|int\s+|void\s+|char\s+|float\s+|double\s+|long\s+|short\s+|struct\s+|typedef\s+|for\s*\(|while\s*\(|if\s*\(|else\b|switch\s*\(|case\s+|return\b|printf\s*\(|scanf\s*\(|main\s*[\(O0]|SELECT\b|FROM\b|WHERE\b|UPDATE\b|INSERT\b|DELETE\b|CREATE\b|\{|\}|[a-zA-Z_]\w*\s*[\[\]\*]*\s*=.*;)/i

function escapeHtml(s) {
  return String(s ?? '')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
}

export function highlightCode(code) {
  let html = escapeHtml(code)
  // 字符串
  html = html.replace(/(&quot;[^&\n]*?&quot;|'[^'\n]*?')/g, '<span class="tok-str">$1</span>')
  // 单行注释
  html = html.replace(/(\/\/[^\n]*)/g, '<span class="tok-com">$1</span>')
  // 数字字面量
  html = html.replace(/(<[^>]+>)|(\b\d+(?:\.\d+)?\b)/g, (m, tag, num) => tag ? tag : `<span class="tok-num">${num}</span>`)
  // 关键字
  html = html.replace(
    /(<[^>]+>)|(\b(?:include|define|int|void|char|float|double|long|short|unsigned|signed|struct|union|enum|typedef|const|static|extern|return|if|else|for|while|do|switch|case|default|break|continue|sizeof|printf|scanf|main|SELECT|FROM|WHERE|AND|OR|NOT|ORDER|BY|GROUP|HAVING|INSERT|INTO|VALUES|UPDATE|SET|DELETE|CREATE|TABLE|PRIMARY|KEY|AS|JOIN|ON|LIKE|BETWEEN|NULL)\b)/g,
    (m, tag, kw) => tag ? tag : `<span class="tok-kw">${kw}</span>`
  )
  // 程序填空位：将 ①-⑩（含两侧空格或下划线）及连续 3+ 下划线渲染为醒目大号下划线填空
  html = html.replace(/(<[^>]+>)|([ _]*([①②③④⑤⑥⑦⑧⑨⑩])[ _]*)|(___{1,})/g, (m, tag, fullCirc, circ, under) => {
    if (tag) return tag
    if (circ) return `<span class="code-blank">${circ}</span>`
    if (under) return `<span class="code-blank">&nbsp;</span>`
    return m
  })
  return html
}

/**
 * 若文本中不含显式 Markdown 代码围栏，自动把连续的 C/SQL 代码行包成围栏代码块，保持兼容美观。
 */
function autoFenceCode(src) {
  if (!src || src.includes('```')) return src
  const lines = src.split('\n')
  const out = []
  let buf = []
  const flush = () => {
    if (!buf.length) return
    if (buf.length >= 2) {
      const joined = buf.join('\n')
      const lang = /\b(SELECT|FROM|WHERE|INSERT|UPDATE|DELETE|CREATE\s+TABLE)\b/i.test(joined) ? 'sql' : 'c'
      out.push('```' + lang, joined, '```')
    } else {
      out.push(...buf)
    }
    buf = []
  }
  for (const line of lines) {
    const trimmed = line.trim()
    const isCode = CODE_LINE_RE.test(line) ||
      (buf.length > 0 && trimmed.length > 0 && /^[\s\w{}\(\)\[\];,=+\-*/%<>!&|"'#.:]+$/.test(trimmed) && !/[\u4e00-\u9fa5]{3,}/.test(trimmed))
    if (isCode) {
      buf.push(line)
    } else {
      flush()
      out.push(line)
    }
  }
  flush()
  return out.join('\n')
}

function createMarked() {
  const m = new Marked({ gfm: true, breaks: true })
  const renderer = {
    html(token) {
      // 禁止原始 HTML 注入，直接安全转义
      return escapeHtml(token.text || token.raw || '')
    },
    code(token) {
      const lang = (token.lang || '').trim().toUpperCase() || 'CODE'
      const body = highlightCode(token.text || '')
      return `<div class="md-code"><div class="md-code-head"><span>${escapeHtml(lang)}</span></div><pre><code>${body}</code></pre></div>`
    },
    table(token) {
      let header = ''
      for (const cell of token.header) {
        header += `<th>${this.parser.parseInline(cell.tokens)}</th>`
      }
      let body = ''
      for (const row of token.rows) {
        let cells = ''
        for (const cell of row) {
          cells += `<td>${this.parser.parseInline(cell.tokens)}</td>`
        }
        body += `<tr>${cells}</tr>`
      }
      return `<div class="md-table-wrap"><table class="md-table"><thead><tr>${header}</tr></thead><tbody>${body}</tbody></table></div>`
    },
    image(token) {
      const href = escapeHtml(token.href || '')
      const alt = escapeHtml(token.text || '题目配图')
      return `<img class="md-img" src="${href}" alt="${alt}" loading="lazy" />`
    }
  }
  m.use({ renderer })
  return m
}

const markedInstance = createMarked()

function renderMathAndMarkdown(raw, inline = false) {
  if (!raw) return ''
  const mathTokens = []
  const putMath = (tex, displayMode) => {
    const idx = mathTokens.length
    let html = ''
    try {
      html = katex.renderToString(tex.trim(), { displayMode, throwOnError: false, strict: false })
    } catch {
      html = escapeHtml(tex)
    }
    mathTokens.push(html)
    return `@@MATHTOKEN${idx}@@`
  }

  // 先提取围栏代码块，避免代码里的 $ 符号（如 C/SQL/金额）被误识别为数学公式
  const codeTokens = []
  let text = inline ? String(raw) : autoFenceCode(String(raw))
  text = text.replace(/```[\s\S]*?```/g, (block) => {
    const idx = codeTokens.length
    codeTokens.push(block)
    return `@@CODETOKEN${idx}@@`
  })

  // 块级公式 $$...$$ 与 \[...\]
  text = text.replace(/\$\$([\s\S]+?)\$\$/g, (_, tex) => putMath(tex, true))
  text = text.replace(/\\\[([\s\S]+?)\\\]/g, (_, tex) => putMath(tex, true))
  // 行内公式 \(...\) 与 $...$（兼容 PaddleOCR-VL 在 $ 内侧带空格的格式，如 $ \text{int } x=1 $）
  text = text.replace(/\\\(([^\n]+?)\\\)/g, (_, tex) => putMath(tex, false))
  text = text.replace(/(?<!\\)\$([^$\n]+?)\$/g, (m, tex) => {
    const trimmed = tex.trim()
    if (!trimmed) return m
    return putMath(trimmed, false)
  })

  // 还原代码块占位符
  text = text.replace(/@@CODETOKEN(\d+)@@/g, (_, i) => codeTokens[Number(i)])

  let html = inline ? markedInstance.parseInline(text) : markedInstance.parse(text)
  // 普通题干中的连续下划线（如 ________）渲染为清晰的填空下划线，避开 HTML 标签和代码块
  html = html.replace(/(<div class="md-code">[\s\S]*?<\/div>)|(<[^>]+>)|(_{3,})/g, (m, codeBlk, tag, under) => {
    if (codeBlk) return codeBlk
    if (tag) return tag
    return '<span class="text-blank"></span>'
  })
  html = html.replace(/@@MATHTOKEN(\d+)@@/g, (_, i) => mathTokens[Number(i)])
  return html
}

export function renderMarkdown(text) {
  return renderMathAndMarkdown(text, false)
}

export function renderInlineMarkdown(text) {
  return renderMathAndMarkdown(text, true)
}

export function cropUrl(paperId, region) {
  if (!region || !region.bbox || region.bbox.length < 4) return ''
  const [x1, y1, x2, y2] = region.bbox
  return `/api/papers/${paperId}/crop?page=${region.page || 1}&x1=${x1}&y1=${y1}&x2=${x2}&y2=${y2}`
}

export function fullPageUrl(paperId, page) {
  return `/api/papers/${paperId}/crop?page=${page || 1}&x1=0&y1=0&x2=1&y2=1`
}
