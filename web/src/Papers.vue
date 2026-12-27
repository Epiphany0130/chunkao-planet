<script setup>
import { computed, defineAsyncComponent, onMounted, onUnmounted, ref } from 'vue'
import { FileText, ArrowRight, Search, Upload, X, Library, BookCheck, Files, ListChecks, ScanText, ClipboardCheck } from 'lucide-vue-next'
import { request } from './api'
import './papers.css'

const Reader = defineAsyncComponent(() => import('./Reader.vue'))
const PaperReview = defineAsyncComponent(() => import('./PaperReview.vue'))

const props = defineProps({ admin: Boolean, username: String })
const emit = defineEmits(['working', 'quick'])

const papers = ref([])
const ocrMap = ref({})
const year = ref(''), subject = ref(''), search = ref(''), state = ref('')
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
const buckets = computed(() => years.value.map(y => ({ year: y, list: filtered.value.filter(p => p.year === y) })).filter(g => g.list.length))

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

function edit(p) {
  error.value = ''; tip.value = ''; file.value = null
  form.value = p ? { ...p } : {
    year: 0, title: '', subject: '软件专业理论', minutes: 120, choices: 50, points: 2,
    written: '简答题:6:5\n案例分析题:6:5\n综合应用题:4:10', answerKey: '', reference: ''
  }
  dialog.value.showModal()
}
function upload(e) {
  file.value = e.target.files[0]
  if (file.value && !form.value.title) form.value.title = file.value.name.replace(/\.pdf$/i, '')
}
function save() {
  run(async () => {
    const { id, title, year, subject, minutes, choices, points, written, answerKey, reference } = form.value
    const meta = { title, year: Number(year), subject, minutes, choices, points, written, answerKey: answerKey.replace(/\s/g, '').toUpperCase(), reference }
    if (meta.answerKey && (!/^[ABCD]+$/.test(meta.answerKey) || meta.answerKey.length !== choices)) {
      throw new Error('请填入 ' + choices + ' 个 A–D 答案，或留空')
    }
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
    const pending = s.needsReviewCount + s.missingCount
    if (pending === 0) return { text: `已数字化 ${s.totalQuestions}题`, cls: 'green' }
    return { text: `已识别 · 待校对 ${pending}题`, cls: 'yellow' }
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

    <div v-for="g in buckets" :key="g.year" class="bucket">
      <h3>{{ g.year ? g.year + ' 年' : '年份待核' }} <span>{{ g.list.length }} 份</span></h3>
      <div v-for="p in g.list" :key="p.id" class="paper-row">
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
          <button v-if="(ocrMap[p.id]?.totalQuestions || 0) > 0" class="text" @click="openReview(p)"><ClipboardCheck />校对</button>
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
    </div>

    <dialog ref="dialog" class="editor" @close="form = null; error = ''">
      <form v-if="form" @submit.prevent="save">
        <div class="row"><h2>{{ form.id ? '试卷配置' : '导入整份试卷' }}</h2><button type="button" aria-label="关闭" @click="dialog.close()"><X /></button></div>
        <p v-if="form.published" class="notice">已发布，需先下架才能修改。</p>
        <p v-if="form.runs" class="hint">已有答卷，题目结构与答案已锁定。</p>
        <fieldset :disabled="form.published">
          <label v-if="!form.id">PDF 原卷 · 一份文件一套卷，请勿附带答案<input type="file" required accept=".pdf" @change="upload"></label>
          <label>试卷名称<input v-model.trim="form.title" required maxlength="120"></label>
          <div class="parts">
            <label>年份（0 为待核）<input required v-model.number="form.year" type="number" min="0" max="2100"></label>
            <label>科目<input required v-model.trim="form.subject" maxlength="40"></label>
            <label>时长（分钟）<input required v-model.number="form.minutes" type="number" min="1" max="600"></label>
          </div>
          <fieldset :disabled="!!form.runs">
            <div class="parts">
              <label>单选题数量<input required v-model.number="form.choices" type="number" min="0" max="300"></label>
              <label>每题分值<input required v-model.number="form.points" type="number" min="1" max="100"></label>
            </div>
            <label>主观题分区 · 每行填写 名称:题数:每题分值<textarea rows="3" v-model.trim="form.written" placeholder="无主观题时清空" /></label>
            <label>单选答案 · 已填 {{ form.answerKey.replace(/\s/g, '').length }} / {{ form.choices }}<textarea rows="2" v-model="form.answerKey" placeholder="按题号依次填 ABCD，留空则不自动判分" /></label>
          </fieldset>
          <label>参考答案与评分说明 · 交卷后可见<textarea rows="4" v-model="form.reference" placeholder="可粘贴原卷主观题参考答案" /></label>
        </fieldset>
        <p class="error">{{ error }}</p>
        <button v-if="!form.published" class="primary" :disabled="busy">{{ busy ? '保存中…' : '保存草稿' }}</button>
      </form>
    </dialog>
  </section>
</template>
