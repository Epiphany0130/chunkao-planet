<script setup>
import { onMounted, onUnmounted, ref, computed, watch } from 'vue'
import {
  ArrowLeft, ChevronLeft, ChevronRight, ZoomIn, ZoomOut, Download,
  Flag, FileText, LayoutGrid, Eye, Clock, CheckCircle2, XCircle, X
} from 'lucide-vue-next'
import { getDocument, GlobalWorkerOptions } from 'pdfjs-dist'
import worker from 'pdfjs-dist/build/pdf.worker.min.mjs?url'
import { request } from './api'
import { renderMarkdown, renderInlineMarkdown, cropUrl, fullPageUrl } from './format'

GlobalWorkerOptions.workerSrc = worker

const props = defineProps({ paper: Object, admin: Boolean, review: Boolean, username: String })
const emit = defineEmits(['close'])
const p = props.paper
const link = '/api/papers/' + p.id + '/file'

// 模式：digital（结构化题目）或 pdf（原卷模式）
const mode = ref('digital')
const structured = ref([])
const solutions = ref({})
const structuredLoaded = ref(false)

// 作答状态
const answers = ref(Array(p.count).fill(''))
const flags = ref({})
const current = ref(0)
const result = ref(null)
const busy = ref(false)
const error = ref('')
const saved = ref(false)
const sheetOpen = ref(false)
const showCropModal = ref(false)
const zoomSrc = ref('')

// 柔和计时器（仅提示用时，不强制收卷）
const elapsed = ref(0)
let clockTimer = null

const storageKey = 'paper:' + props.username + ':' + p.id + ':' + p.count
const filled = computed(() => answers.value.filter(x => x.trim()).length)
const progressPct = computed(() => p.count ? Math.round((filled.value / p.count) * 100) : 0)

// 兜底槽位元数据（未数字化或原卷模式使用）
const slots = []
if (p.choices) for (let i = 0; i < p.choices; i++) slots.push({ label: '单项选择题', num: i + 1, points: p.points, isChoice: true })
for (const g of p.groups) for (let i = 0; i < g.count; i++) slots.push({ label: g.label, num: i + 1, points: g.points, isChoice: false })

const sections = computed(() => {
  const groups = []
  let start = 0
  if (p.choices) {
    groups.push({ label: '单项选择题', start: 0, count: p.choices })
    start = p.choices
  }
  for (const g of p.groups) {
    groups.push({ label: g.label, start, count: g.count })
    start += g.count
  }
  return groups
})

const currentSlot = computed(() => slots[current.value])
const currentQ = computed(() => structured.value[current.value] || null)
const stemHtml = computed(() => renderMarkdown(currentQ.value?.stem || ''))
const currentSolution = computed(() => solutions.value[current.value] || null)

function onStemClick(e) {
  if (e.target && e.target.tagName === 'IMG' && e.target.src) {
    zoomSrc.value = e.target.src
  }
}

const locked = computed(() => props.review || !!result.value || busy.value)
const grading = ref(false)

const writtenCount = computed(() => Math.max(0, p.count - p.choices))
const selfGradedCount = computed(() => Object.keys(result.value?.selfGrades || {}).length)
const totalAwardedScore = computed(() => {
  if (!result.value) return null
  const obj = result.value.score ?? 0
  const wrt = result.value.writtenScore ?? 0
  return obj + wrt
})

function fmtScore(n) {
  if (n == null) return '0'
  return Number.isInteger(n) ? String(n) : Number(n).toFixed(1)
}

async function setSelfGrade(grade) {
  if (!result.value?.runId || grading.value) return
  const curGrade = result.value.selfGrades?.[String(current.value)]
  const next = curGrade === grade ? 'CLEAR' : grade
  grading.value = true
  error.value = ''
  try {
    result.value = await request(`papers/${p.id}/runs/${result.value.runId}/self-grade`, {
      sortOrder: current.value,
      grade: next
    })
  } catch (e) {
    error.value = e.message
  } finally {
    grading.value = false
  }
}

function formatClock(sec) {
  const m = Math.floor(sec / 60)
  const s = sec % 60
  return String(m).padStart(2, '0') + ':' + String(s).padStart(2, '0')
}

function toggleFlag(i) {
  flags.value = { ...flags.value, [i]: !flags.value[i] }
}

function pickChoice(letter) {
  if (locked.value) return
  answers.value[current.value] = answers.value[current.value] === letter ? '' : letter
}

function jumpTo(i) {
  current.value = i
  sheetOpen.value = false
  window.scrollTo({ top: 0, behavior: 'smooth' })
}

// PDF 渲染器（按需延迟加载，仅在切换原卷模式时渲染）
const canvas = ref(), page = ref(1), zoom = ref(100), pdfError = ref(''), pdfLoading = ref(false)
let pdfTask, pdfDoc, pdfRender, serial = 0

async function ensurePdfLoaded() {
  if (pdfDoc) { await drawPdf(); return }
  pdfLoading.value = true
  pdfError.value = ''
  try {
    pdfTask = getDocument({ url: link, isEvalSupported: false })
    pdfDoc = await pdfTask.promise
    await drawPdf()
  } catch {
    pdfLoading.value = false
    pdfError.value = '无法加载原卷，请检查登录状态或直接下载原卷。'
  }
}

async function drawPdf() {
  if (!pdfDoc || !canvas.value) return
  const token = ++serial
  pdfLoading.value = true
  pdfError.value = ''
  try {
    const sheet = await pdfDoc.getPage(page.value)
    if (token !== serial) return
    const base = sheet.getViewport({ scale: 1 })
    const viewport = sheet.getViewport({ scale: Math.min(2100 / base.width, 3200 / base.height) })
    pdfRender?.cancel()
    const node = canvas.value
    node.width = viewport.width; node.height = viewport.height
    pdfRender = sheet.render({ canvas: node, viewport })
    await pdfRender.promise
  } catch {
    if (token === serial) pdfError.value = '本页渲染失败，可下载原卷查看。'
  } finally {
    if (token === serial) pdfLoading.value = false
  }
}

watch(page, drawPdf)
watch(mode, (val) => {
  if (val === 'pdf') {
    if (currentQ.value?.sourcePage) page.value = currentQ.value.sourcePage
    setTimeout(ensurePdfLoaded, 0)
  }
})

async function loadSolutions() {
  try {
    const list = await request(`papers/${p.id}/solutions`)
    const map = {}
    for (const s of list || []) map[s.sortOrder] = s
    solutions.value = map
  } catch {}
}

onMounted(async () => {
  // 1. 拉取结构化题目
  try {
    const qs = await request(`papers/${p.id}/questions`)
    if (Array.isArray(qs) && qs.length === p.count) {
      structured.value = qs
      mode.value = 'digital'
    } else {
      mode.value = 'pdf'
    }
  } catch {
    mode.value = 'pdf'
  } finally {
    structuredLoaded.value = true
  }

  // 2. 恢复上次答卷或本地草稿
  if (props.review) {
    try {
      result.value = await request('papers/' + p.id + '/last')
      if (result.value?.answers) answers.value = result.value.answers
      await loadSolutions()
    } catch {
      error.value = '无法获取上次答卷，请重新登录。'
    }
  } else if (props.admin) {
    await loadSolutions()
  } else {
    try {
      const last = JSON.parse(sessionStorage.getItem(storageKey))
      if (last?.length === p.count) { answers.value = last; saved.value = true }
    } catch {}
    clockTimer = setInterval(() => { if (!result.value) elapsed.value++ }, 1000)
  }

  if (mode.value === 'pdf') await ensurePdfLoaded()
})

onUnmounted(() => {
  serial++
  if (clockTimer) clearInterval(clockTimer)
  pdfRender?.cancel()
  pdfTask?.destroy()
})

watch(answers, () => {
  if (!props.admin && !props.review && !result.value) {
    try { sessionStorage.setItem(storageKey, JSON.stringify(answers.value)); saved.value = true } catch { saved.value = false }
  }
}, { deep: true })

async function submit() {
  if (!filled.value || busy.value) return
  const unanswered = p.count - filled.value
  const msg = (unanswered > 0 ? `还有 ${unanswered} 题未作答。` : '全部题目已作答。') + '确认提交整份答卷？'
  if (!confirm(msg)) return
  busy.value = true
  error.value = ''
  try {
    result.value = await request('papers/' + p.id + '/submit', answers.value)
    await loadSolutions()
    current.value = 0
    sheetOpen.value = false
    try { sessionStorage.removeItem(storageKey) } catch {}
    window.scrollTo({ top: 0, behavior: 'smooth' })
  } catch (e) {
    error.value = e.message
  } finally {
    busy.value = false
  }
}

function correctLetter(i) {
  const key = props.admin ? p.answerKey : result.value?.answerKey
  if (key && i < key.length) return key[i]
  return solutions.value[i]?.answer || ''
}

function answerSourceInfo(i) {
  const src = solutions.value[i]?.answerSource || ''
  if (src === 'KB') return { title: '标准答案', tag: '知识库标准答案', cls: 'src-kb' }
  if (src === 'STANDARD') return { title: '标准答案', tag: '原卷标准答案', cls: 'src-std' }
  if (src === 'AI') return { title: 'AI 参考答案', tag: 'AI 分析 · 仅供参考', cls: 'src-ai' }
  // 兜底：若原卷自带了客观题标准答案表
  if (i < p.choices && p.answerKey && i < p.answerKey.length) {
    return { title: '标准答案', tag: '原卷标准答案', cls: 'src-std' }
  }
  return { title: '参考答案', tag: '', cls: '' }
}

function mark(i) {
  if ((result.value || props.review) && i < p.choices) {
    const ans = correctLetter(i)
    if (ans) return answers.value[i] === ans ? 'green' : 'pink'
  }
  if ((result.value || props.review) && i >= p.choices) {
    const g = result.value?.selfGrades?.[String(i)]
    if (g === 'FULL') return 'green'
    if (g === 'HALF') return 'yellow'
    if (g === 'WRONG') return 'pink'
  }
  if (flags.value[i]) return 'yellow'
  return answers.value[i]?.trim() ? 'orange' : ''
}

function optionCardClass(letter) {
  const picked = answers.value[current.value] === letter
  const ans = correctLetter(current.value)
  if ((result.value || props.review) && ans) {
    if (letter === ans) return 'opt-card good'
    if (picked && letter !== ans) return 'opt-card bad'
    return 'opt-card'
  }
  return picked ? 'opt-card picked' : 'opt-card'
}
</script>

<template>
  <section class="reader" :class="{ 'has-mobile-bar': mode === 'digital' }">
    <!-- 顶部栏 -->
    <div class="exam-topbar">
      <div class="exam-title-group">
        <button class="text" :disabled="busy" @click="emit('close')"><ArrowLeft />返回{{ admin ? '试卷管理' : '试卷库' }}</button>
        <h2>{{ paper.title }}</h2>
        <p class="hint">
          {{ p.year || '年份待核' }} 年 · {{ p.subject }} · 满分 {{ p.total }} 分 · 建议 {{ p.minutes }} 分钟
        </p>
      </div>
      <div class="exam-toolbar">
        <span v-if="!admin && !review && !result" class="clock-pill" title="已用时（不强制收卷）">
          <Clock /> {{ formatClock(elapsed) }}
        </span>
        <div v-if="structured.length" class="mode-switch">
          <button :class="{ active: mode === 'digital' }" @click="mode = 'digital'">数字化做题</button>
          <button :class="{ active: mode === 'pdf' }" @click="mode = 'pdf'"><FileText />原卷 PDF</button>
        </div>
        <button
          v-if="!admin && !review && !result"
          class="primary submit-top"
          :disabled="busy || !filled"
          @click="submit"
        >{{ busy ? '提交中…' : '交卷' }}</button>
      </div>
    </div>

    <!-- 交卷结果横幅 -->
    <div v-if="result" class="result-banner">
      <div>
        <strong>
          <template v-if="result.score != null">
            当前总分：{{ fmtScore(totalAwardedScore) }} / {{ p.total }} 分
            <span class="score-breakdown">（客观题 {{ result.score }} 分<template v-if="writtenCount"> + 主观题自评 {{ fmtScore(result.writtenScore) }} 分</template>）</span>
          </template>
          <template v-else>
            已交卷 · 主观题自评 {{ fmtScore(result.writtenScore) }} 分
          </template>
        </strong>
        <small v-if="writtenCount">
          主观题请对照每题下方的参考答案与解析进行自评（对 / 半对 / 错），自评得分自动计入总分。
        </small>
      </div>
      <div class="actions">
        <span class="pill-stat">已答 {{ filled }} / {{ p.count }}</span>
        <span v-if="writtenCount" class="pill-stat">主观自评 {{ selfGradedCount }} / {{ writtenCount }}</span>
      </div>
    </div>

    <p v-if="error" class="error">{{ error }}</p>

    <!-- ===================== 模式一：数字化结构化做题 ===================== -->
    <div v-if="mode === 'digital' && structured.length" class="digital-layout">
      <!-- 主体单题卡片 -->
      <article class="question-card" v-if="currentQ">
        <div class="row q-header">
          <div class="pills">
            <span class="orange">{{ currentQ.sectionName }}</span>
            <strong>第 {{ current + 1 }} 题 <small class="inline-total">/ 共 {{ p.count }} 题</small></strong>
            <span class="plain">{{ currentQ.points }} 分</span>
          </div>
          <div class="q-tools">
            <button
              v-if="currentQ.sourceRegions?.length || currentQ.sourcePage"
              class="text"
              @click="showCropModal = true"
            ><Eye />查看原题</button>
            <button
              class="text"
              :class="{ 'flag-on': flags[current] }"
              @click="toggleFlag(current)"
            ><Flag />{{ flags[current] ? '已标记' : '标记疑问' }}</button>
          </div>
        </div>

        <!-- 题干区（支持 Markdown、表格、代码高亮与 KaTeX 数学公式） -->
        <div class="q-stem" @click="onStemClick">
          <div v-if="currentQ.reviewStatus === 'MISSING' || !currentQ.stem.trim()" class="notice">
            本题暂未提取到完整文字，请点击右上角“查看原题”或切换“原卷 PDF”对照作答。
          </div>
          <div v-else class="md-body" v-html="stemHtml"></div>
        </div>

        <!-- 单选题卡片选项 -->
        <div v-if="current < p.choices" class="option-cards">
          <button
            v-for="(letter, oi) in ['A', 'B', 'C', 'D']"
            :key="letter"
            :class="optionCardClass(letter)"
            :disabled="locked"
            @click="pickChoice(letter)"
          >
            <span class="opt-circle">{{ letter }}</span>
            <span class="opt-body md-inline" v-html="renderInlineMarkdown(currentQ.options?.[oi] || '（请点击右上角查看原题）')"></span>
            <CheckCircle2 v-if="(result || review) && correctLetter(current) === letter" class="opt-icon ok" />
            <XCircle v-else-if="(result || review) && answers[current] === letter && correctLetter(current) && answers[current] !== correctLetter(current)" class="opt-icon no" />
          </button>
        </div>

        <!-- 主观题作答区 -->
        <div v-else class="written-area">
          <label>
            你的作答（{{ currentSlot.label }} · 第 {{ currentSlot.num }} 小题）
            <textarea
              v-model="answers[current]"
              maxlength="5000"
              rows="7"
              :disabled="locked"
              placeholder="请按题目要求分点或分步骤作答…"
            />
          </label>
          <small class="char-count">{{ (answers[current] || '').length }} / 5000 字</small>
        </div>

        <!-- 交卷后 / 管理员预览：清晰分块展示参考答案、AI 解析与主观题自评 -->
        <template v-if="result || review || admin">
          <!-- 单选题答案与解析 -->
          <div v-if="current < p.choices && (correctLetter(current) || currentSolution?.analysis)" class="solution-stack">
            <div class="sol-card sol-answer">
              <div class="row">
                <div class="sol-head-inline">
                  <strong>{{ answerSourceInfo(current).title }}：{{ correctLetter(current) || '待补充' }}</strong>
                  <span v-if="answerSourceInfo(current).tag" :class="['ans-src-badge', answerSourceInfo(current).cls]">
                    {{ answerSourceInfo(current).tag }}
                  </span>
                </div>
                <span v-if="(result || review) && correctLetter(current)" :class="answers[current] === correctLetter(current) ? 'green' : 'pink'">
                  {{ answers[current] === correctLetter(current) ? `回答正确（+${currentSlot.points} 分）` : answers[current] ? `你的选择：${answers[current]}（0 分）` : '未作答（0 分）' }}
                </span>
              </div>
            </div>
            <div v-if="currentSolution?.analysis" class="sol-card sol-analysis">
              <div class="sol-title">题目解析（AI 解析）</div>
              <div class="sol-text md-body" v-html="renderMarkdown(currentSolution.analysis)"></div>
            </div>
          </div>

          <!-- 主观题：参考答案卡片 + 解析卡片 + 自评栏（对 / 半对 / 错） -->
          <div v-else-if="current >= p.choices" class="solution-stack">
            <div class="sol-card sol-answer">
              <div class="sol-title sol-head-inline">
                <span>{{ answerSourceInfo(current).title }}</span>
                <span v-if="answerSourceInfo(current).tag" :class="['ans-src-badge', answerSourceInfo(current).cls]">
                  {{ answerSourceInfo(current).tag }}
                </span>
              </div>
              <div v-if="currentSolution?.answer" class="sol-text md-body" v-html="renderMarkdown(currentSolution.answer)"></div>
              <p v-else class="hint">参考答案正在整理补充中，可查看底部整卷评分说明。</p>
            </div>

            <div v-if="currentSolution?.analysis" class="sol-card sol-analysis">
              <div class="sol-title">题目解析（AI 解析）</div>
              <div class="sol-text md-body" v-html="renderMarkdown(currentSolution.analysis)"></div>
            </div>

            <div v-if="result && !admin" class="self-grade-bar">
              <span class="sg-label">自评</span>
              <div class="sg-btns">
                <button
                  type="button"
                  :disabled="grading"
                  :class="['sg-btn sg-full', { active: result.selfGrades?.[String(current)] === 'FULL' }]"
                  @click="setSelfGrade('FULL')"
                >答对了 <b>+{{ currentSlot.points }}分</b></button>
                <button
                  type="button"
                  :disabled="grading"
                  :class="['sg-btn sg-half', { active: result.selfGrades?.[String(current)] === 'HALF' }]"
                  @click="setSelfGrade('HALF')"
                >半对 <b>+{{ fmtScore(currentSlot.points / 2) }}分</b></button>
                <button
                  type="button"
                  :disabled="grading"
                  :class="['sg-btn sg-wrong', { active: result.selfGrades?.[String(current)] === 'WRONG' }]"
                  @click="setSelfGrade('WRONG')"
                >答错了 <b>0分</b></button>
              </div>
            </div>
          </div>
        </template>

        <!-- 底部切题操作（桌面端） -->
        <div class="row q-footer">
          <button class="secondary" :disabled="current === 0" @click="jumpTo(current - 1)"><ChevronLeft />上一题</button>
          <button class="text" @click="toggleFlag(current)"><Flag />{{ flags[current] ? '取消疑问标记' : '标记疑问' }}</button>
          <button v-if="current < p.count - 1" class="primary" @click="jumpTo(current + 1)">下一题<ChevronRight /></button>
          <button v-else-if="!admin && !review && !result" class="primary" :disabled="busy || !filled" @click="submit">{{ busy ? '提交中…' : '提交整卷' }}</button>
          <span v-else class="hint">已是最后一题</span>
        </div>

        <details v-if="admin ? p.reference : result?.reference" class="ref-details">
          <summary>查看整卷主观题参考答案与评分说明</summary>
          <div>{{ admin ? p.reference : result.reference }}</div>
        </details>
      </article>

      <!-- 右侧答题卡（桌面常驻，手机端变为抽屉） -->
      <div v-if="sheetOpen" class="sheet-backdrop" @click="sheetOpen = false"></div>
      <aside class="sheet-panel" :class="{ open: sheetOpen }">
        <div class="row sheet-head">
          <strong>{{ admin ? '答题卡预览' : result ? '答卷回顾' : '答题卡' }}</strong>
          <small>已答 {{ filled }} / {{ p.count }}</small>
          <button class="text mobile-only" aria-label="关闭答题卡" @click="sheetOpen = false"><X /></button>
        </div>

        <div class="progress-track"><div class="progress-fill" :style="{ width: progressPct + '%' }"></div></div>

        <div class="legend">
          <span><i class="dot orange"></i>已答</span>
          <span><i class="dot plain"></i>未答</span>
          <span><i class="dot yellow"></i>疑问</span>
          <template v-if="result || review">
            <span><i class="dot green"></i>正确</span>
            <span><i class="dot pink"></i>错误</span>
          </template>
        </div>

        <div class="sheet-sections">
          <div v-for="sec in sections" :key="sec.label" class="sheet-sec">
            <h4>{{ sec.label }} <span>({{ sec.count }}题)</span></h4>
            <div class="answer-grid">
              <button
                v-for="idx in sec.count"
                :key="sec.start + idx - 1"
                :class="[mark(sec.start + idx - 1), { focus: sec.start + idx - 1 === current }]"
                @click="jumpTo(sec.start + idx - 1)"
              >{{ sec.start + idx }}</button>
            </div>
          </div>
        </div>

        <template v-if="!admin && !review && !result">
          <button class="primary submit-side" :disabled="busy || !filled" @click="submit">
            {{ busy ? '提交中…' : `提交整卷（${filled}/${p.count}）` }}
          </button>
          <small class="save-tip">{{ saved ? '答案已自动暂存在当前浏览器标签页。' : '点击选项或输入后将自动暂存进度。' }}</small>
        </template>
      </aside>

      <!-- 手机端底部固定导航栏 -->
      <div class="mobile-bar">
        <button class="secondary" :disabled="current === 0" @click="jumpTo(current - 1)"><ChevronLeft />上一题</button>
        <button class="sheet-trigger" @click="sheetOpen = true"><LayoutGrid />{{ current + 1 }} / {{ p.count }}</button>
        <button v-if="current < p.count - 1" class="primary" @click="jumpTo(current + 1)">下一题<ChevronRight /></button>
        <button v-else-if="!admin && !review && !result" class="primary" :disabled="busy || !filled" @click="submit">交卷</button>
        <button v-else class="secondary" @click="sheetOpen = true">答题卡</button>
      </div>
    </div>

    <!-- ===================== 模式二：原卷 PDF 模式（完整保留） ===================== -->
    <div v-else-if="structuredLoaded" class="desk">
      <div class="viewer">
        <div class="row">
          <button aria-label="上一页" :disabled="page === 1" @click="page--"><ChevronLeft /></button>
          <select v-model="page" aria-label="原卷页码"><option v-for="i in p.pages" :key="i" :value="i">第 {{ i }} / {{ p.pages }} 页</option></select>
          <button aria-label="下一页" :disabled="page === p.pages" @click="page++"><ChevronRight /></button>
          <button aria-label="缩小" :disabled="zoom <= 100" @click="zoom -= 25"><ZoomOut /></button>
          {{ zoom }}%
          <button aria-label="放大" :disabled="zoom >= 300" @click="zoom += 25"><ZoomIn /></button>
          <a :href="link" download aria-label="下载原卷"><Download /></a>
        </div>
        <div class="sheet">
          <p v-if="pdfLoading">正在加载试卷…</p>
          <p class="error">{{ pdfError }}</p>
          <canvas ref="canvas" v-show="!pdfLoading && !pdfError" :style="{ width: zoom + '%' }" />
        </div>
      </div>
      <aside>
        <div class="row"><strong>{{ admin ? '答题卡预览' : result ? '答卷回顾' : '答题卡' }}</strong><small>已答 {{ filled }} / {{ p.count }}</small></div>
        <div class="answer-grid">
          <button v-for="(q, i) in slots" :key="i" :class="[mark(i), { focus: i === current }]" @click="current = i">{{ i + 1 }}</button>
        </div>
        <b>{{ currentSlot.label }} · 组内第 {{ currentSlot.num }} 题（{{ currentSlot.points }} 分）</b>
        <div v-if="current < p.choices" class="choices">
          <button v-for="c in 'ABCD'" :key="c" :class="{ orange: answers[current] === c }" :disabled="locked" @click="pickChoice(c)">{{ c }}</button>
        </div>
        <textarea v-else v-model="answers[current]" maxlength="5000" rows="5" :disabled="locked" placeholder="按原题小问顺序填写答案" />
        <small v-if="(admin ? p.answerKey : result?.answerKey)?.[current]">参考选项 {{ (admin ? p.answerKey : result.answerKey)[current] }}</small>
        <div class="row step">
          <button class="text" :disabled="!current" @click="current--">上一题</button>
          <button class="text" :disabled="current === p.count - 1" @click="current++">下一题</button>
        </div>
        <template v-if="!admin && !review && !result">
          <button class="primary" :disabled="busy || !filled" @click="submit">{{ busy ? '提交中…' : '提交整卷' }}</button>
          <small>{{ saved ? '未交卷的答案暂存在本标签页。' : '选择题按原卷顺序填写，主观题分区作答。' }}</small>
        </template>
        <details v-if="admin ? p.reference : result?.reference"><summary>查看参考答案与评分说明</summary><div>{{ admin ? p.reference : result.reference }}</div></details>
      </aside>
    </div>

    <!-- 查看原题弹窗 -->
    <div v-if="showCropModal && currentQ" class="lightbox" @click.self="showCropModal = false">
      <div class="crop-modal">
        <div class="row">
          <strong>原卷第 {{ currentQ.sourcePage }} 页 · 第 {{ current + 1 }} 题原图</strong>
          <button class="text" @click="showCropModal = false"><X />关闭</button>
        </div>
        <div class="crop-modal-body">
          <template v-if="currentQ.sourceRegions?.length">
            <img v-for="(reg, i) in currentQ.sourceRegions" :key="i" :src="cropUrl(p.id, reg)" alt="原题区域" />
          </template>
          <img v-else :src="fullPageUrl(p.id, currentQ.sourcePage)" alt="原卷整页" />
        </div>
      </div>
    </div>

    <!-- 纯大图放大弹窗 -->
    <div v-if="zoomSrc" class="lightbox" @click="zoomSrc = ''">
      <img :src="zoomSrc" alt="放大原题" />
    </div>
  </section>
</template>
