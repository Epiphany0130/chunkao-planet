<script setup>
import { computed, ref } from 'vue'
import { ArrowLeft, Check, Video } from 'lucide-vue-next'
import { request } from './api'
const props = defineProps({ items:Array, exam:Boolean, title:String })
const emit = defineEmits(['leave','refresh','expired'])
const index = ref(0)
const choices = ref(props.items.map(()=>-1))
const results = ref([])
const busy = ref(false)
const error = ref('')
const done = ref(false)
const question = computed(()=>props.items[index.value])
const key = computed(()=>results.value[index.value])
const score = computed(()=>results.value.filter((item,i)=>item.answer===choices.value[i]).length)
const missing = computed(()=>choices.value.filter(n=>n<0).length)
function leave(){
  if (!busy.value && (done.value || !props.exam || missing.value===props.items.length || confirm('退出后本次小测的选择将丢失，确定退出？'))) emit('leave')
}
async function submit() {
  if (busy.value) return
  error.value=''
  if (props.exam && missing.value) {
    index.value=choices.value.indexOf(-1)
    error.value='请完成所有题目后交卷'
    return
  }
  busy.value=true
  try {
    const ids=props.exam ? props.items.map(q=>q.id) : [question.value.id]
    const answers=props.exam ? choices.value : [choices.value[index.value]]
    const response=await request('submit',{ids,answers})
    if (props.exam) {
      results.value=response
      index.value=0
      done.value=true
    } else results.value[index.value]=response[0]
    emit('refresh')
  } catch(e) {
    if(e.status===401) emit('expired')
    else error.value=e.message
  } finally {busy.value=false}
}
function advance(){
  if(index.value<props.items.length-1) index.value++
  else if(!done.value){done.value=true;index.value=0}
  else emit('leave')
}
defineExpose({leave})
</script>
<template>
  <section class="quiz">
    <button class="text" @click="leave"><ArrowLeft/> 返回</button>
    <div class="row"><h2>{{ title }}</h2><span>{{ index+1 }} / {{ items.length }}</span></div>
    <div v-if="done" class="notice">已完成 · 答对 {{ score }} / {{ items.length }} 题，正确率 {{ Math.round(score*100/items.length) }}%</div>
    <div v-if="exam || done" class="numbers">
      <button v-for="(item,i) in items" :key="item.id" :disabled="busy" :class="{active:index===i,picked:choices[i]>=0}" @click="index=i;error=''">{{ i+1 }}</button>
    </div>
    <article>
      <small>{{ question.subject }}　/　{{ question.topic }}　·　单选题</small>
      <h3>{{ question.text }}</h3>
      <button v-for="(option,i) in question.options" :key="i" class="option" :class="{picked:choices[index]===i,good:key?.answer===i,bad:key && choices[index]===i && key.answer!==i}" :disabled="busy || !!key" @click="choices[index]=i;error=''">
        <b>{{ 'ABCD'[i] }}</b>{{ option }}<Check v-if="key?.answer===i"/>
      </button>
      <div v-if="key" class="notice">
        <strong>{{ key.answer===choices[index]?'回答正确':'回答错误' }} · 答案 {{ 'ABCD'[key.answer] }}</strong>
        <p>{{ key.note }}</p>
        <a v-if="key.video" :href="'https://www.bilibili.com/video/'+key.video+'/'" target="_blank" rel="noopener"><Video/> 看相关课程</a>
      </div>
      <p class="error" role="alert">{{error}}</p>
      <div class="actions">
        <button v-if="exam && !done && index<items.length-1" class="secondary" @click="index++" :disabled="busy">下一题</button>
        <button v-if="!key" class="primary" @click="submit" :disabled="busy || (!exam && choices[index]<0)">{{ exam?'交卷':'提交答案' }}</button>
        <button v-else class="primary" @click="advance">{{ index<items.length-1?'下一题':done?'返回首页':'查看结果' }}</button>
      </div>
    </article>
  </section>
</template>
