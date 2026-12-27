<script setup>
import { computed, onMounted, ref, watch } from 'vue'
import { ArrowLeft, CheckCircle2, RotateCcw, RefreshCw, ChevronLeft, ChevronRight, ZoomIn, AlertTriangle, FileImage } from 'lucide-vue-next'
import { request } from './api'
import { cropUrl, fullPageUrl, renderMarkdown, renderInlineMarkdown } from './format'

const props = defineProps({ paper: Object })
const emit = defineEmits(['close'])

const questions = ref([])
const loading = ref(true)
const saving = ref(false)
const error = ref('')
const tip = ref('')
const onlyPending = ref(false)
const currentIdx = ref(0)
const showFullPage = ref(false)
const previewMd = ref(false)
const zoomSrc = ref('')

const form = ref(null)

const visibleQuestions = computed(() =>
  onlyPending.value
    ? questions.value.filter(q => q.reviewStatus === 'NEEDS_REVIEW' || q.reviewStatus === 'MISSING')
    : questions.value
)

const currentQuestion = computed(() => visibleQuestions.value[currentIdx.value] || null)

const stats = computed(() => {
  const all = questions.value
  return {
    total: all.length,
    reviewed: all.filter(q => q.reviewStatus === 'REVIEWED').length,
    autoOk: all.filter(q => q.reviewStatus === 'AUTO_OK').length,
    pending: all.filter(q => q.reviewStatus === 'NEEDS_REVIEW').length,
    missing: all.filter(q => q.reviewStatus === 'MISSING').length
  }
})

function syncForm(q) {
  if (!q) { form.value = null; return }
  const opts = q.questionType === 'SINGLE_CHOICE'
    ? [q.options?.[0] || '', q.options?.[1] || '', q.options?.[2] || '', q.options?.[3] || '']
    : [...(q.options || [])]
  form.value = {
    id: q.id,
    sectionName: q.sectionName || '',
    originalNumber: q.originalNumber || '',
    questionType: q.questionType || 'SINGLE_CHOICE',
    stem: q.stem || '',
    options: opts,
    answer: q.answer || '',
    analysis: q.analysis || '',
    points: q.points || 2,
    reviewStatus: q.reviewStatus || 'NEEDS_REVIEW'
  }
  showFullPage.value = false
}

watch(currentQuestion, (q) => syncForm(q), { immediate: true })
watch(onlyPending, () => { currentIdx.value = 0 })

async function load() {
  loading.value = true
  error.value = ''
  try {
    questions.value = await request(`admin/papers/${props.paper.id}/questions`)
    if (currentIdx.value >= visibleQuestions.value.length) currentIdx.value = 0
    syncForm(currentQuestion.value)
  } catch (e) {
    error.value = e.message
  } finally {
    loading.value = false
  }
}

onMounted(load)

async function save(markReviewed = true, goNext = false) {
  if (!form.value || saving.value) return
  saving.value = true
  error.value = ''
  tip.value = ''
  try {
    const payload = {
      ...form.value,
      reviewStatus: markReviewed ? 'REVIEWED' : form.value.reviewStatus
    }
    const updated = await request(`admin/papers/${props.paper.id}/questions/${form.value.id}`, payload)
    const idx = questions.value.findIndex(x => x.id === updated.id)
    if (idx !== -1) questions.value[idx] = updated
    tip.value = markReviewed ? '已保存并标记为已校对' : '已保存修改'
    if (goNext) {
      if (onlyPending.value) {
        if (currentIdx.value >= visibleQuestions.value.length) currentIdx.value = Math.max(0, visibleQuestions.value.length - 1)
      } else if (currentIdx.value < visibleQuestions.value.length - 1) {
        currentIdx.value++
      }
    } else {
      syncForm(currentQuestion.value)
    }
  } catch (e) {
    error.value = e.message
  } finally {
    saving.value = false
  }
}

async function restore() {
  if (!form.value || saving.value) return
  if (!confirm('确认恢复为原始 OCR 识别结果？当前未保存或已校对的修改将被覆盖。')) return
  saving.value = true
  error.value = ''
  tip.value = ''
  try {
    const updated = await request(`admin/papers/${props.paper.id}/questions/${form.value.id}/restore`, {})
    const idx = questions.value.findIndex(x => x.id === updated.id)
    if (idx !== -1) questions.value[idx] = updated
    syncForm(updated)
    tip.value = '已恢复为原始 OCR 识别结果'
  } catch (e) {
    error.value = e.message
  } finally {
    saving.value = false
  }
}

async function reRunOcr() {
  if (!confirm('重新识别将更新未校对题目，已标记“已校对”的题目会被保留。确认继续？')) return
  saving.value = true
  error.value = ''
  tip.value = ''
  try {
    await request(`admin/papers/${props.paper.id}/ocr`, { force: false })
    tip.value = '已提交后台重新识别任务，请稍后刷新查看。'
  } catch (e) {
    error.value = e.message
  } finally {
    saving.value = false
  }
}

function statusLabel(st) {
  return { REVIEWED: '已校对', AUTO_OK: '自动通过', NEEDS_REVIEW: '待校对', MISSING: '未识别' }[st] || st
}

function statusClass(st) {
  return { REVIEWED: 'green', AUTO_OK: 'plain', NEEDS_REVIEW: 'yellow', MISSING: 'pink' }[st] || 'plain'
}
</script>

<template>
  <section class="review-page">
    <div class="row review-head">
      <div>
        <button class="text" @click="emit('close')"><ArrowLeft />返回试卷管理</button>
        <h2>{{ paper.title }} · 题目人工校对</h2>
        <div class="pills review-stats">
          <span class="plain">共 {{ stats.total }} 题</span>
          <span class="green">已校对 {{ stats.reviewed }}</span>
          <span class="plain">自动通过 {{ stats.autoOk }}</span>
          <span class="yellow">待校对 {{ stats.pending }}</span>
          <span v-if="stats.missing" class="pink">缺失 {{ stats.missing }}</span>
        </div>
      </div>
      <div class="actions">
        <label class="toggle-check">
          <input type="checkbox" v-model="onlyPending" />
          <span>仅看待校对与缺失 ({{ stats.pending + stats.missing }})</span>
        </label>
        <button class="secondary" :disabled="saving" @click="reRunOcr"><RefreshCw />重新识别</button>
      </div>
    </div>

    <p v-if="error" class="error">{{ error }}</p>
    <p v-if="tip" class="notice">{{ tip }}</p>
    <p v-if="loading" class="notice">正在加载结构化题目…</p>
    <p v-else-if="!questions.length" class="notice">本卷尚未执行 OCR 结构化识别，请返回试卷管理点击“开始识别”。</p>
    <p v-else-if="!visibleQuestions.length" class="notice">太棒了！当前筛选条件下没有待校对的题目。</p>

    <template v-else-if="currentQuestion && form">
      <div class="review-nav">
        <button
          v-for="(q, i) in visibleQuestions"
          :key="q.id"
          :class="[statusClass(q.reviewStatus), { focus: i === currentIdx }]"
          :title="`${q.sectionName} 第${q.originalNumber}题 (${statusLabel(q.reviewStatus)})`"
          @click="currentIdx = i"
        >
          {{ q.sortOrder + 1 }}
        </button>
      </div>

      <div class="review-desk">
        <!-- 左侧：原始 PDF 题目区域对照 -->
        <div class="review-source">
          <div class="row source-bar">
            <strong>
              <FileImage />原卷第 {{ currentQuestion.sourcePage }} 页对照
              <small v-if="currentQuestion.ocrConfidence">置信度 {{ Math.round(currentQuestion.ocrConfidence * 100) }}%</small>
            </strong>
            <div class="actions">
              <button class="text" @click="showFullPage = !showFullPage">
                {{ showFullPage ? '切回题目区域' : '查看整页原卷' }}
              </button>
            </div>
          </div>

          <div class="source-images">
            <template v-if="showFullPage || !currentQuestion.sourceRegions?.length">
              <img
                :src="fullPageUrl(paper.id, currentQuestion.sourcePage)"
                alt="原卷整页"
                @click="zoomSrc = fullPageUrl(paper.id, currentQuestion.sourcePage)"
              />
            </template>
            <template v-else>
              <div v-for="(reg, idx) in currentQuestion.sourceRegions" :key="idx" class="crop-box">
                <small>第 {{ reg.page }} 页区域</small>
                <img
                  :src="cropUrl(paper.id, reg)"
                  alt="原题区域截图"
                  @click="zoomSrc = cropUrl(paper.id, reg)"
                />
              </div>
            </template>
            <p class="hint"><ZoomIn /> 点击图片可放大查看细节</p>
          </div>
        </div>

        <!-- 右侧：结构化题目编辑器 -->
        <div class="review-editor">
          <div class="row">
            <div class="pills">
              <strong>全卷第 {{ currentQuestion.sortOrder + 1 }} 题</strong>
              <span :class="statusClass(currentQuestion.reviewStatus)">{{ statusLabel(currentQuestion.reviewStatus) }}</span>
              <span v-if="currentQuestion.hasCode" class="orange">含代码</span>
              <span v-if="currentQuestion.hasImage" class="yellow">含图表</span>
            </div>
            <div class="actions">
              <button class="text" type="button" @click="previewMd = !previewMd">{{ previewMd ? '返回编辑' : '预览效果' }}</button>
              <button class="text" :disabled="saving" @click="restore"><RotateCcw />恢复原始识别</button>
            </div>
          </div>

          <div v-if="previewMd" class="md-preview-box">
            <div class="md-body" v-html="renderMarkdown(form.stem)"></div>
            <div v-if="form.questionType === 'SINGLE_CHOICE'" class="option-cards">
              <div v-for="(lbl, oi) in ['A', 'B', 'C', 'D']" :key="lbl" class="opt-card">
                <span class="opt-circle">{{ lbl }}</span>
                <span class="opt-body md-inline" v-html="renderInlineMarkdown(form.options[oi])"></span>
              </div>
            </div>
          </div>

          <div v-if="currentQuestion.reviewStatus === 'MISSING'" class="notice warn-box">
            <AlertTriangle /> 该题未被自动切分到，请对照左侧原卷补录题干与选项（不会影响其他题号与答案对齐）。
          </div>

          <div class="editor-grid">
            <label>所属大题<input v-model.trim="form.sectionName" /></label>
            <label>原卷题号<input v-model.trim="form.originalNumber" /></label>
            <label>题型
              <select v-model="form.questionType">
                <option value="SINGLE_CHOICE">单项选择题</option>
                <option value="SHORT_ANSWER">简答题</option>
                <option value="CASE_ANALYSIS">案例分析题</option>
                <option value="COMPREHENSIVE">综合应用题</option>
                <option value="SUBJECTIVE">其他主观题</option>
              </select>
            </label>
            <label>分值<input type="number" min="0" max="100" v-model.number="form.points" /></label>
          </div>

          <label>题干内容（支持 Markdown 表格、代码块与 $LaTeX$ 数学公式）
            <textarea rows="5" v-model="form.stem" placeholder="输入或修正题干内容，支持 Markdown 表格、```c 代码块与 $公式$…" />
          </label>

          <template v-if="form.questionType === 'SINGLE_CHOICE'">
            <div class="opt-editor">
              <label v-for="(lbl, oi) in ['A', 'B', 'C', 'D']" :key="lbl" class="opt-row">
                <span class="opt-tag">{{ lbl }}</span>
                <input v-model="form.options[oi]" :placeholder="`选项 ${lbl} 内容`" />
              </label>
            </div>
            <div class="ans-picker">
              <span>正确答案：</span>
              <button
                v-for="c in ['A', 'B', 'C', 'D']"
                :key="c"
                type="button"
                :class="['ans-btn', { orange: form.answer === c }]"
                @click="form.answer = form.answer === c ? '' : c"
              >{{ c }}</button>
              <small v-if="!form.answer">（未配置）</small>
            </div>
          </template>
          <template v-else>
            <label>参考答案
              <textarea rows="3" v-model="form.answer" placeholder="输入主观题参考答案或得分点…" />
            </label>
          </template>

          <label>题目解析
            <textarea rows="3" v-model="form.analysis" placeholder="可选：补充知识点与解题思路，学生交卷后可见" />
          </label>

          <div class="row review-actions">
            <div class="actions">
              <button class="secondary" :disabled="currentIdx <= 0" @click="currentIdx--"><ChevronLeft />上一题</button>
              <button class="secondary" :disabled="currentIdx >= visibleQuestions.length - 1" @click="currentIdx++">下一题<ChevronRight /></button>
            </div>
            <div class="actions">
              <button class="secondary" :disabled="saving" @click="save(true, false)"><CheckCircle2 />保存已校对</button>
              <button class="primary" :disabled="saving" @click="save(true, true)">保存并下一题</button>
            </div>
          </div>
        </div>
      </div>
    </template>

    <!-- 放大原图弹窗 -->
    <div v-if="zoomSrc" class="lightbox" @click="zoomSrc = ''">
      <img :src="zoomSrc" alt="放大原题" />
    </div>
  </section>
</template>
