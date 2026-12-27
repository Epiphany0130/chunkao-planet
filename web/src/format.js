/**
 * 题干与代码块安全分段及轻量语法高亮工具（纯前端，零 XSS 风险）。
 */
const CODE_LINE_RE = /^\s*(#include|#define|int\s+|void\s+|char\s+|float\s+|double\s+|long\s+|short\s+|struct\s+|typedef\s+|for\s*\(|while\s*\(|if\s*\(|else\b|switch\s*\(|case\s+|return\b|printf\s*\(|scanf\s*\(|main\s*[\(O0]|SELECT\b|FROM\b|WHERE\b|UPDATE\b|INSERT\b|DELETE\b|CREATE\b|\{|\}|[a-zA-Z_]\w*\s*[\[\]\*]*\s*=.*;)/i

export function splitStemBlocks(stem) {
  if (!stem) return []
  const lines = stem.split('\n')
  const blocks = []
  let buf = []
  let mode = null

  const flush = () => {
    if (!buf.length) return
    blocks.push({ type: mode, text: buf.join('\n') })
    buf = []
  }

  for (const line of lines) {
    const isCode = CODE_LINE_RE.test(line) || (mode === 'code' && /^[\s\w{}\(\)\[\];,=+\-*/%<>!&|"'#.:]+$/.test(line.trim()) && line.trim().length > 0 && !/[\u4e00-\u9fa5]{3,}/.test(line))
    const nextMode = isCode ? 'code' : 'text'
    if (mode && nextMode !== mode) flush()
    mode = nextMode
    buf.push(line)
  }
  flush()
  return blocks
}

function escapeHtml(s) {
  return s.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
}

const KW_RE = /\b(include|define|int|void|char|float|double|long|short|unsigned|signed|struct|union|enum|typedef|const|static|extern|return|if|else|for|while|do|switch|case|default|break|continue|sizeof|printf|scanf|main|SELECT|FROM|WHERE|AND|OR|NOT|ORDER|BY|GROUP|HAVING|INSERT|INTO|VALUES|UPDATE|SET|DELETE|CREATE|TABLE|PRIMARY|KEY|AS|JOIN|ON|LIKE|BETWEEN|NULL)\b/g

export function highlightCode(code) {
  let html = escapeHtml(code)
  // 字符串高亮
  html = html.replace(/(&quot;[^&]*?&quot;|"[^"\n]*?"|'[^'\n]*?')/g, '<span class="tok-str">$1</span>')
  // 注释高亮
  html = html.replace(/(\/\/[^\n]*)/g, '<span class="tok-com">$1</span>')
  // 关键字高亮（避开已插入的 span 标签）
  html = html.replace(/(<[^>]+>)|(\b(?:include|define|int|void|char|float|double|long|short|unsigned|signed|struct|union|enum|typedef|const|static|extern|return|if|else|for|while|do|switch|case|default|break|continue|sizeof|printf|scanf|main|SELECT|FROM|WHERE|AND|OR|NOT|ORDER|BY|GROUP|HAVING|INSERT|INTO|VALUES|UPDATE|SET|DELETE|CREATE|TABLE|PRIMARY|KEY|AS|JOIN|ON|LIKE|BETWEEN|NULL)\b)/g,
    (m, tag, kw) => tag ? tag : `<span class="tok-kw">${kw}</span>`)
  return html
}

export function cropUrl(paperId, region) {
  if (!region || !region.bbox || region.bbox.length < 4) return ''
  const [x1, y1, x2, y2] = region.bbox
  return `/api/papers/${paperId}/crop?page=${region.page || 1}&x1=${x1}&y1=${y1}&x2=${x2}&y2=${y2}`
}

export function fullPageUrl(paperId, page) {
  return `/api/papers/${paperId}/crop?page=${page || 1}&x1=0&y1=0&x2=1&y2=1`
}
