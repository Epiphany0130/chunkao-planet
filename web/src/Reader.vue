<script setup>
import {onMounted,onUnmounted,ref,computed,watch} from 'vue'
import {ArrowLeft,ChevronLeft,ChevronRight,ZoomIn,ZoomOut,Download} from 'lucide-vue-next'
import {getDocument,GlobalWorkerOptions} from 'pdfjs-dist'
import worker from 'pdfjs-dist/build/pdf.worker.min.mjs?url'
import {request} from './api'
GlobalWorkerOptions.workerSrc=worker
const props=defineProps({paper:Object,admin:Boolean,review:Boolean,username:String})
const emit=defineEmits(['close'])
const p=props.paper
const link='/api/papers/'+p.id+'/file'
const canvas=ref(),page=ref(1),zoom=ref(100),pdfError=ref(''),loading=ref(true),error=ref('')
const busy=ref(false),result=ref(null),answers=ref(Array(p.count).fill('')),current=ref(0)
const filled=computed(()=>answers.value.filter(x=>x.trim()).length)
const storageKey='paper:'+props.username+':'+p.id+':'+p.count
const saved=ref(false)
const questions=[]
if(p.choices) for(let i=0;i<p.choices;i++)questions.push({label:'单选题',num:i+1,points:p.points})
for(const g of p.groups)for(let i=0;i<g.count;i++)questions.push({label:g.label,num:i+1,points:g.points})
const item=computed(()=>questions[current.value])
let task,pdf,render,serial=0
async function draw(){
  if(!pdf)return
  const token=++serial
  loading.value=true
  pdfError.value=''
  try{
    const sheet=await pdf.getPage(page.value)
    if(token!==serial)return
    const base=sheet.getViewport({scale:1})
    const viewport=sheet.getViewport({scale:Math.min(2100/base.width,3200/base.height)})
    render?.cancel()
    const node=canvas.value
    node.width=viewport.width;node.height=viewport.height
    render=sheet.render({canvas:node,viewport})
    await render.promise
  }catch(e){if(token===serial)pdfError.value='本页渲染失败，可下载原卷查看。'}
  finally{if(token===serial)loading.value=false}
}
watch(page,draw)
onMounted(async()=>{
  if(props.review){
    try{
      result.value=await request('papers/'+p.id+'/last')
      answers.value=result.value.answers
    }catch{error.value='无法获取上次答卷，请重新登录。'}
  }else if(!props.admin){
    try{
      const last=JSON.parse(sessionStorage.getItem(storageKey))
      if(last?.length===p.count){answers.value=last;saved.value=true}
    }catch{}
  }
  try{
    task=getDocument({url:link,isEvalSupported:false})
    pdf=await task.promise
    await draw()
  }catch{loading.value=false;pdfError.value='无法加载原卷，请检查登录状态或重新选卷。'}
})
onUnmounted(()=>{serial++;render?.cancel();task?.destroy()})
watch(answers,()=>{
  if(!props.admin&&!props.review&&!result.value){
    try{sessionStorage.setItem(storageKey,JSON.stringify(answers.value));saved.value=true}catch{saved.value=false}
  }
},{deep:true})
async function submit(){
  if(!filled.value||busy.value)return
  if(!confirm((filled.value<p.count?'还有 '+(p.count-filled.value)+' 题未答。':'')+'确认提交整份答卷？'))return
  busy.value=true
  try{
    result.value=await request('papers/'+p.id+'/submit',answers.value)
    current.value=0
    try{sessionStorage.removeItem(storageKey)}catch{}
  }catch(e){error.value=e.message}
  finally{busy.value=false}
}
function mark(i){
  if(result.value?.answerKey?.[i])return answers.value[i]===result.value.answerKey[i]?'green':'pink'
  return answers.value[i]?.trim()?'orange':''
}
</script>
<template>
  <section class="reader">
    <button class="text" :disabled="busy" @click="emit('close')"><ArrowLeft/>返回{{admin?'试卷管理':'试卷库'}}</button>
    <h2>{{paper.title}}</h2>
    <p class="hint">{{p.year||'年份待核'}}　·　{{p.subject}}　·　满分 {{p.total}} 分　·　建议用时 {{p.minutes}} 分钟</p>
    <div class="desk">
      <div class="viewer">
        <div class="row">
          <button aria-label="上一页" :disabled="page===1" @click="page--"><ChevronLeft/></button>
          <select v-model="page" aria-label="原卷页码"><option v-for="i in p.pages" :key="i" :value="i">第 {{i}} / {{p.pages}} 页</option></select>
          <button aria-label="下一页" :disabled="page===p.pages" @click="page++"><ChevronRight/></button>
          <button aria-label="缩小" :disabled="zoom<=100" @click="zoom-=25"><ZoomOut/></button>
          {{zoom}}%
          <button aria-label="放大" :disabled="zoom>=300" @click="zoom+=25"><ZoomIn/></button>
          <a :href="link" download aria-label="下载原卷"><Download/></a>
        </div>
        <div class="sheet"><p v-if="loading">正在加载试卷…</p><p class="error">{{pdfError}}</p>
          <canvas ref="canvas" v-show="!loading&&!pdfError" :style="{width:zoom+'%'}"/>
        </div>
      </div>
      <aside>
        <div class="row"><strong>{{admin?'答题卡预览':result?'答卷回顾':'答题卡'}}</strong><small>已答 {{filled}} / {{p.count}}</small></div>
        <div v-if="result" class="notice">
          <b>{{result.score==null?'已交卷 · 本卷未配置自动判分':'选择题 '+result.score+' / '+p.choices*p.points+' 分'}}</b>
          <small v-if="p.written">主观题已记录，未计入选择题得分。</small>
        </div>
        <div class="answer-grid">
          <button v-for="(q,i) in questions" :key="i" :class="[mark(i),{focus:i===current}]" @click="current=i">{{i+1}}</button>
        </div>
        <b>{{item.label}} · 组内第 {{item.num}} 题（{{item.points}} 分）</b>
        <div v-if="current<p.choices" class="choices">
          <button v-for="c in 'ABCD'" :key="c" :class="{orange:answers[current]===c}" :disabled="review||!!result||busy" @click="answers[current]=answers[current]===c?'':c">{{c}}</button>
        </div>
        <textarea v-else v-model="answers[current]" maxlength="5000" rows="5" :disabled="review||!!result||busy" placeholder="按原题小问顺序填写答案"/>
        <small v-if="(admin?p.answerKey:result?.answerKey)?.[current]">参考选项 {{(admin?p.answerKey:result.answerKey)[current]}}</small>
        <div class="row step">
          <button class="text" :disabled="!current" @click="current--">上一题</button>
          <button class="text" :disabled="current===p.count-1" @click="current++">下一题</button>
        </div>
        <p class="error">{{error}}</p>
        <template v-if="!admin&&!review&&!result">
          <button class="primary" :disabled="busy||!filled" @click="submit">{{busy?'提交中…':'提交整卷'}}</button>
          <small>{{saved?'未交卷的答案暂存在本标签页。':'选择题按原卷顺序填写，主观题分区作答。'}}</small>
        </template>
        <details v-if="admin?p.reference:result?.reference"><summary>查看参考答案与评分说明</summary><div>{{admin?p.reference:result.reference}}</div></details>
      </aside>
    </div>
  </section>
</template>
