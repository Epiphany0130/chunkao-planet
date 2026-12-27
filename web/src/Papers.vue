<script setup>
import { computed, defineAsyncComponent, onMounted, onUnmounted, ref } from 'vue'
import { FileText, ArrowRight, ArrowLeft, Search, Upload, X, Library, BookCheck, Files, ListChecks, ScanText, ClipboardCheck, Plus, Trash2, FolderOpen } from 'lucide-vue-next'
import { request } from './api'
import './papers.css'

const Reader = defineAsyncComponent(() => import('./Reader.vue'))
const PaperReview = defineAsyncComponent(() => import('./PaperReview.vue'))

const props = defineProps({ admin: Boolean, username: String })
const emit = defineEmits(['working', 'quick'])

const papers = ref([])
const ocrMap = ref({})
const year = ref(''), subject = ref(''), search = ref(''), state = ref('')
const activeSeries = ref(null)
const active = ref(null), reviewMode = ref(false), reviewPaper = ref(null)
const form = ref(null), dialog = ref(), file = ref(), error = ref(''), busy = ref(false), tip = ref('')
let pollTimer = null

const years = computed(() => [...new Set(papers.value.map(p => p.year))].sort((a, b) => b - a))
const subjects = computed(() => [...new Set(papers.value.map(p => p.subject))])
const filtered = computed(() => papers.value.filter(p =>
  (year.value === '' || year.value === p.year) &&
  (!subject.value || subject.value === p.subject) &&
  (!state.value || (state.value === '已发布') === p.published) &&
  (p.subject + p.title).toLowerCase().includes(search.value.trim().toLowerCase())
))
const CN_NUM = { 一: 1, 二: 2, 三: 3, 四: 4, 五: 5, 六: 6, 七: 7, 八: 8, 九: 9, 十: 10 }
function parseSeries(title) {
  const t = (title || '').trim()
  let m = t.match(/^(.+?)\s*·\s*第\s*(\d+)\s*套$/)
  if (m) return { series: m[1].trim(), index: Number(m[2]), shortTitle: `第 ${Number(m[2])} 套`, numbered: true }
  m = t.match(/^(.+?)[（(]([一二三四五六七八九十]|\d+)[）)]$/)
  if (m) {
    const idx = CN_NUM[m[2]] || Number(m[2])
    return { series: m[1].trim(), index: idx, shortTitle: `第 ${idx} 套`, numbered: true }
  }
  m = t.match(/^(.+?)\s*·\s*(.+)$/)
  if (m) return { series: m[1].trim(), index: 0, shortTitle: m[2].trim(), numbered: false }
  return null
}

const buckets = computed(() => years.value.map(y => {
  const list = filtered.value.filter(p => p.year === y)
  const seriesMap = new Map()
  const items = []
  for (const p of list) {
    const info = parseSeries(p.title)
    if (info) {
      if (!seriesMap.has(info.series)) {
        const group = { kind: 'series', key: `${y}:${info.series}`, name: info.series, year: y, subject: p.subject, papers: [] }
        seriesMap.set(info.series, group)
        items.push(group)
      }
      seriesMap.get(info.series).papers.push({ ...p, _index: info.index, _shortTitle: info.shortTitle })
    } else {
      items.push({ kind: 'single', key: `p:${p.id}`, paper: p })
    }
  }
  for (const it of items) {
    if (it.kind === 'series') {
      it.papers.sort((a, b) => a._index - b._index)
    }
  }
  return { year: y, count: list.length, items }
}).filter(g => g.count))

const activeSeriesPapers = computed(() => {
  if (!activeSeries.value) return []
  return papers.value
    .map(p => ({ p, info: parseSeries(p.title) }))
    .filter(x => x.info && x.info.series === activeSeries.value.name && x.p.year === activeSeries.value.year)
    .sort((a, b) => a.info.index - b.info.index)
    .map(x => ({ ...x.p, _shortTitle: x.info.shortTitle }))
})

const stats = computed(() => {
  const digitized = papers.value.filter(p => (ocrMap.value[p.id]?.totalQuestions || 0) > 0).length
  return [
    [Files, '全部试卷', papers.value.length],
    [BookCheck, '已发布', papers.value.filter(p => p.published).length],
    [ScanText, '已数字化', digitized],
    [ListChecks, '累计交卷', papers.value.reduce((s, p) => s + p.runs, 0)]
  ]
})

function reset() { year.value = ''; subject.value = ''; state.value = ''; search.value = '' }

async function loadOcrSummary() {
  if (!props.admin) return
  try {
    ocrMap.value = await request('admin/papers/ocr-summary') || {}
    const anyRunning = Object.values(ocrMap.value).some(s =>
      s?.latestJob && ['PENDING', 'RUNNING'].includes(s.latestJob.status)
    )
    if (anyRunning && !pollTimer) {
      pollTimer = setInterval(loadOcrSummary, 2500)
    } else if (!anyRunning && pollTimer) {
      clearInterval(pollTimer)
      pollTimer = null
    }
  } catch {}
}

async function reload() {
  papers.value = await request(props.admin ? 'admin/papers' : 'papers')
  if (props.admin) await loadOcrSummary()
}

async function run(fn) {
  if (busy.value) return
  error.value = ''; tip.value = ''; busy.value = true
  try { await fn() } catch (e) { error.value = e.message } finally { busy.value = false }
}

onMounted(() => run(reload))
onUnmounted(() => { if (pollTimer) clearInterval(pollTimer) })

function open(p, last = false) {
  active.value = p; reviewMode.value = last; emit('working', true); window.scrollTo(0, 0)
}
function openReview(p) {
  reviewPaper.value = p; emit('working', true); window.scrollTo(0, 0)
}
function close() {
  active.value = null; reviewPaper.value = null; emit('working', false); run(reload)
}

function parseWrittenRows(written) {
  return (written || '').split(/\r?\n/).filter(l => l.trim()).map(l => {
    const [label = '', count = '1', points = '5'] = l.trim().split(/[:：]/)
    return { label, count: Number(count) || 1, points: Number(points) || 1 }
  })
}

const formTotalChoiceScore = computed(() => form.value ? (Number(form.value.choices) || 0) * (Number(form.value.points) || 0) : 0)
const formTotalWrittenScore = computed(() => form.value ? form.value.writtenRows.reduce((s, r) => s + (Number(r.count) || 0) * (Number(r.points) || 0), 0) : 0)
const formTotalCount = computed(() => form.value ? (Number(form.value.choices) || 0) + form.value.writtenRows.reduce((s, r) => s + (Number(r.count) || 0), 0) : 0)
const showBulkKey = ref(false)
const bulkKeyInput = ref('')

function edit(p) {
  error.value = ''; tip.value = ''; file.value = null; showBulkKey.value = false
  if (p) {
    const keyArr = Array.from({ length: p.choices || 0 }, (_, i) => (p.answerKey || '')[i] || '')
    form.value = { ...p, writtenRows: parseWrittenRows(p.written), keyArr }
  } else {
    form.value = {
      year: new Date().getFullYear(), title: '', subject: '软件专业理论', minutes: 120, choices: 50, points: 2,
      writtenRows: [
        { label: '简答题', count: 6, points: 5 },
        { label: '案例分析题', count: 6, points: 5 },
        { label: '综合应用题', count: 4, points: 10 }
      ],
      keyArr: Array(50).fill(''),
      reference: ''
    }
  }
  dialog.value.showModal()
}

function syncChoiceKeyLen() {
  if (!form.value) return
  const n = Math.max(0, Math.min(300, Number(form.value.choices) || 0))
  const old = form.value.keyArr || []
  form.value.keyArr = Array.from({ length: n }, (_, i) => old[i] || '')
}

function addWrittenRow() {
  form.value.writtenRows.push({ label: '解答题', count: 2, points: 10 })
}

function removeWrittenRow(i) {
  form.value.writtenRows.splice(i, 1)
}

function applyBulkKey() {
  const cleaned = bulkKeyInput.value.replace(/[^ABCDabcd]/g, '').toUpperCase()
  const n = Number(form.value.choices) || 0
  form.value.keyArr = Array.from({ length: n }, (_, i) => cleaned[i] || '')
  showBulkKey.value = false
  bulkKeyInput.value = ''
}

function upload(e) {
  file.value = e.target.files[0]
  if (file.value && !form.value.title) form.value.title = file.value.name.replace(/\.pdf$/i, '')
}
function save() {
  run(async () => {
    const { id, title, year, subject, minutes, choices, points, writtenRows, keyArr, reference } = form.value
    const written = writtenRows.filter(r => r.label.trim()).map(r => `${r.label.trim()}:${Number(r.count)}:${Number(r.points)}`).join('\n')
    const filledKeys = (keyArr || []).filter(Boolean)
    if (filledKeys.length > 0 && filledKeys.length !== choices) {
      throw new Error(`单选答案已选 ${filledKeys.length} / ${choices} 题，请全部配齐或全部清空`)
    }
    const answerKey = filledKeys.length === choices ? keyArr.join('') : ''
    const meta = { title, year: Number(year), subject, minutes, choices, points, written, answerKey, reference }
    if (id) await request('admin/papers/' + id + '/edit', meta)
    else {
      if (!file.value || file.value.size > 40 * 1024 * 1024) throw new Error('请选择不超过 40 MB 的 PDF 原卷')
      const data = new FormData()
      data.append('file', file.value); data.append('meta', JSON.stringify(meta))
      await request('admin/papers', data)
    }
    dialog.value.close(); form.value = null; reset()
    tip.value = '已保存为草稿。检查原卷和答题卡后即可发布。'
    await reload()
  })
}
function change(p, remove = false) {
  const action = remove ? '删除草稿' : p.published ? '下架' : '发布'
  if (!confirm('确认' + action + '《' + p.title + '》？' + (remove ? '删除后不可恢复。' : p.published ? '学生将无法继续交卷。' : '登录学生将可查看这份原卷。'))) return
  run(async () => {
    await request('admin/papers/' + p.id + (remove ? '/remove' : '/publish'), remove ? {} : !p.published)
    tip.value = '已' + action; await reload()
  })
}

function startOcr(p) {
  run(async () => {
    await request(`admin/papers/${p.id}/ocr`, { force: false })
    tip.value = `已启动《${p.title}》的后台 OCR 结构化识别，已人工校对的题目将被保留。`
    await loadOcrSummary()
  })
}

function startOcrAll() {
  if (!confirm('确认对所有尚未数字化的试卷启动后台批量 OCR 入库？（将自动复用本地识别缓存）')) return
  run(async () => {
    const jobs = await request('admin/papers/ocr-all', { force: false })
    tip.value = jobs?.length ? `已将 ${jobs.length} 套试卷加入后台识别队列，进度将自动刷新。` : '所有试卷均已完成数字化。'
    await loadOcrSummary()
  })
}

function ocrBadge(p) {
  const s = ocrMap.value[p.id]
  if (!s) return { text: '未识别', cls: 'plain' }
  const job = s.latestJob
  if (job && (job.status === 'PENDING' || job.status === 'RUNNING')) {
    const pct = job.totalPages ? Math.round((job.donePages / job.totalPages) * 100) : 0
    return { text: `识别中 ${job.donePages}/${job.totalPages}页 (${pct}%)`, cls: 'orange' }
  }
  if (job && job.status === 'FAILED' && s.totalQuestions === 0) {
    return { text: '识别失败', cls: 'pink' }
  }
  if (s.totalQuestions > 0) {
    return { text: `已数字化 ${s.totalQuestions} 题`, cls: 'green' }
  }
  return { text: '未识别', cls: 'plain' }
}
</script>

<template>
  <PaperReview v-if="reviewPaper" :paper="reviewPaper" @close="close" />
  <Reader v-else-if="active" :paper="active" :admin="admin" :review="reviewMode" :username="username" @close="close" />
  <section v-else class="library">
    <div class="row">
      <div>
        <h2><Library />{{ admin ? '试卷管理' : '试卷库' }}</h2>
        <p class="hint">{{ admin ? '上传原卷、一键 OCR 数字化、人工校对题目后即可发布。' : '先选年份，再选择一份完整试卷开始在线作答。' }}</p>
      </div>
      <div v-if="admin" class="actions">
        <button class="secondary" :disabled="busy" @click="startOcrAll"><ScanText />批量数字化</button>
        <button class="primary" @click="edit()"><Upload />导入试卷</button>
      </div>
      <button v-else class="secondary" @click="emit('quick')">样题小测 <ArrowRight /></button>
    </div>

    <div v-if="admin" class="metrics">
      <div v-for="([icon, label, n]) in stats" :key="label"><component :is="icon" /><span>{{ label }}</span><b>{{ n }}</b></div>
    </div>

    <div class="filters">
      <label><Search /><input v-model="search" aria-label="查找试卷" placeholder="搜索试卷名称、科目" /></label>
      <select v-model="year" aria-label="年份"><option value="">全部年份</option><option v-for="y in years" :key="y" :value="y">{{ y ? y + ' 年' : '年份待核' }}</option></select>
      <select v-model="subject" aria-label="科目"><option value="">全部科目</option><option v-for="s in subjects" :key="s">{{ s }}</option></select>
      <select v-if="admin" v-model="state" aria-label="状态"><option value="">全部状态</option><option>已发布</option><option>草稿</option></select>
      <button class="text" @click="reset">重置</button><small>共 {{ filtered.length }} 份</small>
    </div>

    <p v-if="error && !form" class="error">{{ error }}</p>
    <p v-if="tip" class="notice">{{ tip }}</p>
    <p v-if="!filtered.length" class="notice">{{ busy ? '正在加载…' : papers.length ? '没有符合条件的试卷，请更换筛选条件。' : '还没有试卷。' }}</p>

    <!-- 套卷合集内页：点击“鸿翼24年综合卷”或“全真模拟终极密卷”后展示 第 1 套 ~ 第 10 套 -->
    <template v-if="activeSeries">
      <div class="series-detail-head">
        <button class="text" @click="activeSeries = null"><ArrowLeft />返回全部试卷</button>
        <h3>{{ activeSeries.name }} <span>{{ activeSeries.year ? activeSeries.year + ' 年 · ' : '' }}共 {{ activeSeriesPapers.length }} 套</span></h3>
      </div>
      <div v-for="p in activeSeriesPapers" :key="p.id" class="paper-row">
        <i class="orange"><FileText /></i>
        <div class="paper-name">
          <strong>{{ p._shortTitle }}</strong>
          <small>{{ p.subject }}　·　{{ p.pages }} 页　·　{{ p.count }} 题　·　{{ p.total }} 分　·　{{ p.minutes }} 分钟</small>
        </div>
        <div class="pills">
          <span v-if="admin" :class="p.published ? 'green' : 'yellow'">{{ p.published ? '已发布' : '草稿' }}</span>
          <span v-if="admin" :class="ocrBadge(p).cls">{{ ocrBadge(p).text }}</span>
          <span :class="p.graded ? 'green' : 'plain'">{{ p.graded ? '客观题判分' : '仅记录作答' }}</span>
          <small v-if="admin">交卷 {{ p.runs }} 次</small>
        </div>
        <div class="actions" v-if="admin">
          <button class="text" @click="startOcr(p)">{{ (ocrMap[p.id]?.totalQuestions || 0) > 0 ? '重识别' : '开始识别' }}</button>
          <button v-if="(ocrMap[p.id]?.totalQuestions || 0) > 0" class="text" @click="openReview(p)"><ClipboardCheck />题目管理</button>
          <button class="text" @click="open(p)">预览</button>
          <button class="text" @click="edit(p)">{{ p.published ? '查看配置' : '编辑' }}</button>
          <button v-if="!p.published && !p.runs" class="text" @click="change(p, true)">删除</button>
          <button :class="p.published ? 'secondary' : 'primary'" @click="change(p)">{{ p.published ? '下架' : '发布' }}</button>
        </div>
        <div class="actions" v-else>
          <button v-if="p.runs" class="text" @click="open(p, true)">上次答卷</button>
          <button class="secondary" @click="open(p)">{{ p.runs ? '再次作答' : '开始作答' }}<ArrowRight /></button>
        </div>
      </div>
    </template>

    <!-- 默认按年份列表：套卷自动折叠为合集卡片，单卷直接展示 -->
    <template v-else>
      <div v-for="g in buckets" :key="g.year" class="bucket">
        <h3>{{ g.year ? g.year + ' 年' : '年份待核' }} <span>{{ g.count }} 份</span></h3>
        <template v-for="item in g.items" :key="item.key">
          <!-- 套卷合集行 -->
          <div v-if="item.kind === 'series' && item.papers.length >= 2" class="paper-row series-row" @click="activeSeries = { name: item.name, year: item.year }">
            <i class="orange"><FolderOpen /></i>
            <div class="paper-name">
              <strong>{{ item.name }}</strong>
              <small>
                {{ item.subject }}　·　共 {{ item.papers.length }} {{ item.papers.every(x => x._shortTitle.startsWith('第 ')) ? `套（第 1–${item.papers.length} 套）` : '份' }}　·　{{ item.papers[0].total }} 分　·　{{ item.papers[0].minutes }} 分钟
              </small>
            </div>
            <div class="pills">
              <span class="orange">合集 · {{ item.papers.length }} 份</span>
              <span v-if="admin" class="green">已发布 {{ item.papers.filter(x => x.published).length }}/{{ item.papers.length }}</span>
            </div>
            <div class="actions">
              <button class="secondary" type="button">进入选套<ArrowRight /></button>
            </div>
          </div>

          <!-- 单份试卷行 -->
          <div v-else class="paper-row" v-for="p in (item.kind === 'series' ? item.papers : [item.paper])" :key="p.id">
            <i class="orange"><FileText /></i>
            <div class="paper-name">
              <strong>{{ p.title }}</strong>
              <small>{{ p.subject }}　·　{{ p.pages }} 页　·　{{ p.count }} 题　·　{{ p.total }} 分　·　{{ p.minutes }} 分钟</small>
            </div>
            <div class="pills">
              <span v-if="admin" :class="p.published ? 'green' : 'yellow'">{{ p.published ? '已发布' : '草稿' }}</span>
              <span v-if="admin" :class="ocrBadge(p).cls">{{ ocrBadge(p).text }}</span>
              <span :class="p.graded ? 'green' : 'plain'">{{ p.graded ? '客观题判分' : '仅记录作答' }}</span>
              <small v-if="admin">交卷 {{ p.runs }} 次</small>
            </div>
            <div class="actions" v-if="admin">
              <button class="text" @click="startOcr(p)">{{ (ocrMap[p.id]?.totalQuestions || 0) > 0 ? '重识别' : '开始识别' }}</button>
              <button v-if="(ocrMap[p.id]?.totalQuestions || 0) > 0" class="text" @click="openReview(p)"><ClipboardCheck />题目管理</button>
              <button class="text" @click="open(p)">预览</button>
              <button class="text" @click="edit(p)">{{ p.published ? '查看配置' : '编辑' }}</button>
              <button v-if="!p.published && !p.runs" class="text" @click="change(p, true)">删除</button>
              <button :class="p.published ? 'secondary' : 'primary'" @click="change(p)">{{ p.published ? '下架' : '发布' }}</button>
            </div>
            <div class="actions" v-else>
              <button v-if="p.runs" class="text" @click="open(p, true)">上次答卷</button>
              <button class="secondary" @click="open(p)">{{ p.runs ? '再次作答' : '开始作答' }}<ArrowRight /></button>
            </div>
          </div>
        </template>
      </div>
    </template>

    <dialog ref="dialog" class="editor editor-modern" @close="form = null; error = ''">
      <form v-if="form" @submit.prevent="save">
        <div class="editor-head">
          <div>
            <h2>{{ form.id ? '试卷配置' : '导入整份试卷' }}</h2>
            <small>共 {{ formTotalCount }} 题 · 客观题 {{ formTotalChoiceScore }} 分 + 主观题 {{ formTotalWrittenScore }} 分 = 满分 {{ formTotalChoiceScore + formTotalWrittenScore }} 分</small>
          </div>
          <button type="button" class="close-btn" aria-label="关闭" @click="dialog.close()"><X /></button>
        </div>

        <div class="editor-body">
          <div v-if="form.published" class="status-banner">当前试卷已发布，如需修改配置请先在列表点击“下架”。</div>
          <div v-else-if="form.runs" class="status-banner">已有学生提交答卷，题目结构与客观题答案已锁定保护。</div>

          <fieldset :disabled="form.published">
            <!-- 分组 1：基本信息 -->
            <div class="form-card">
              <h4>基本信息</h4>
              <label v-if="!form.id" class="file-drop">
                <span>PDF 原卷（单份 ≤ 40 MB，不含答案）</span>
                <input type="file" required accept=".pdf" @change="upload">
              </label>
              <label>试卷名称<input v-model.trim="form.title" required maxlength="120" placeholder="例如：2024年山东省春季高考模拟试卷（一）"></label>
              <div class="parts">
                <label>年份<input required v-model.number="form.year" type="number" min="0" max="2100"></label>
                <label>科目
                  <input required v-model.trim="form.subject" maxlength="40" list="subject-presets" placeholder="选择或输入科目">
                  <datalist id="subject-presets">
                    <option value="软件专业理论" /><option value="C 语言与 Access 数据库" />
                    <option value="C 语言" /><option value="Access 数据库" />
                    <option value="Photoshop" /><option value="计算机组装与维护" />
                    <option value="语文" /><option value="数学" /><option value="英语" />
                  </datalist>
                </label>
                <label>建议用时（分钟）<input required v-model.number="form.minutes" type="number" min="1" max="600"></label>
              </div>
            </div>

            <!-- 分组 2：题型与分值 -->
            <fieldset :disabled="!!form.runs" class="form-card">
              <h4>题型与分值结构</h4>
              <div class="parts">
                <label>单选题数量<input required v-model.number="form.choices" type="number" min="0" max="300" @input="syncChoiceKeyLen"></label>
                <label>每题分值<input required v-model.number="form.points" type="number" min="1" max="100"></label>
                <div class="subtotal-box"><span>单选小计</span><b>{{ formTotalChoiceScore }} 分</b></div>
              </div>

              <div class="written-builder">
                <div class="row">
                  <span class="sub-label">主观题分区</span>
                  <button v-if="!form.published && !form.runs" type="button" class="text" @click="addWrittenRow"><Plus />添加分区</button>
                </div>
                <div v-for="(r, ri) in form.writtenRows" :key="ri" class="written-row">
                  <input v-model.trim="r.label" placeholder="分区名称（如简答题）" required />
                  <div class="mini-num"><input v-model.number="r.count" type="number" min="1" max="100" required /><span>题</span></div>
                  <div class="mini-num"><input v-model.number="r.points" type="number" min="1" max="100" required /><span>分/题</span></div>
                  <small class="row-sub">{{ (r.count || 0) * (r.points || 0) }}分</small>
                  <button v-if="!form.published && !form.runs" type="button" class="icon-del" aria-label="删除分区" @click="removeWrittenRow(ri)"><Trash2 /></button>
                </div>
                <small v-if="!form.writtenRows.length" class="hint">当前为纯选择题试卷，无主观题分区。</small>
              </div>
            </fieldset>

            <!-- 分组 3：单选答案可视化网格 -->
            <fieldset v-if="form.choices > 0" :disabled="!!form.runs" class="form-card">
              <div class="row">
                <h4>单选答案（已配 {{ form.keyArr.filter(Boolean).length }} / {{ form.choices }}）</h4>
                <div v-if="!form.published && !form.runs" class="actions">
                  <button type="button" class="text" @click="showBulkKey = !showBulkKey">{{ showBulkKey ? '收起粘贴' : '批量粘贴答案' }}</button>
                  <button v-if="form.keyArr.some(Boolean)" type="button" class="text" @click="form.keyArr = Array(form.choices).fill('')">清空</button>
                </div>
              </div>
              <div v-if="showBulkKey" class="bulk-key-box">
                <textarea rows="2" v-model="bulkKeyInput" placeholder="粘贴连续的 ABCD 字母（自动忽略空格与换行）" />
                <button type="button" class="secondary" @click="applyBulkKey">填充到下方答案格</button>
              </div>
              <div class="key-grid">
                <div v-for="(val, ki) in form.keyArr" :key="ki" class="key-cell">
                  <span class="key-idx">{{ ki + 1 }}</span>
                  <div class="key-opts">
                    <button
                      v-for="c in ['A', 'B', 'C', 'D']"
                      :key="c"
                      type="button"
                      :class="{ on: val === c }"
                      @click="form.keyArr[ki] = val === c ? '' : c"
                    >{{ c }}</button>
                  </div>
                </div>
              </div>
            </fieldset>

            <!-- 分组 4：参考答案与评分说明 -->
            <div class="form-card">
              <h4>主观题参考答案与评分说明（交卷后可见）</h4>
              <textarea rows="4" v-model="form.reference" placeholder="支持 Markdown 文本，可粘贴原卷主观题参考答案与评分要点" />
            </div>
          </fieldset>
          <p class="error">{{ error }}</p>
        </div>

        <div class="editor-foot">
          <button type="button" class="secondary" @click="dialog.close()">{{ form.published ? '关闭' : '取消' }}</button>
          <button v-if="!form.published" class="primary" :disabled="busy">{{ busy ? '保存中…' : '保存草稿' }}</button>
        </div>
      </form>
    </dialog>
  </section>
</template>
