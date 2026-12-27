<script setup>
import { ref, computed, onMounted } from 'vue'
import { ArrowRight, ChevronRight, CirclePlay, Monitor, PenTool, Database, Code2, BookOpen, Calculator, Languages, Shuffle, X, LogOut, Orbit as Ring, NotebookPen, ExternalLink, Library, LockKeyhole, ArrowLeft, BookMarked } from 'lucide-vue-next'
import Orbit from './Orbit.vue'
import Quiz from './Quiz.vue'
import Papers from './Papers.vue'
import { courses, duration } from './courses'
import { request } from './api'

const subjects=[
  ['组装与维护',Monitor,'orange'],['Photoshop',PenTool,'green'],['Access',Database,'pink'],['C 语言',Code2,'yellow'],
  ['语文',BookOpen,'pink'],['数学',Calculator,'yellow'],['英语',Languages,'green'],['混合练习',Shuffle,'orange']
]
const nav=computed(()=>['首页','课程中心','在线刷题','试卷库','错题本',...(user.value?.admin?['管理后台']:[])])
const working=ref(false)
const page=ref('首页'), group=ref('全部'), course=ref(null)
const visible=computed(()=>group.value==='全部'?subjects:group.value==='专业课'?subjects.slice(0,4):subjects.slice(4,7))
const user=ref(null), busy=ref(false), error=ref(''), dialog=ref(), signup=ref(false)
const form=ref({name:'',email:'',password:''})
const quiz=ref(null)
let pending=null
function auth(action=null){
  pending=action
  signup.value=false
  error.value=''
  form.value={name:'',email:'',password:''}
  dialog.value.showModal()
}
async function run(fn){
  if(busy.value)return
  busy.value=true
  error.value=''
  try{await fn()}catch(e){
    if(e.status===401 && !dialog.value.open){user.value=null;auth()}
    error.value=e.message
  }finally{busy.value=false}
}
async function refresh(){ user.value=await request('me') }
onMounted(()=>run(async()=>{
  await refresh()
  if(location.hash==='#papers') go('试卷库')
  if(location.hash==='#admin') go('管理后台')
}))
function login(){
  run(async()=>{
    user.value=await request(signup.value?'register':'login',form.value)
    form.value.password=''
    dialog.value.close()
    if(pending) await pending()
    pending=null
  })
}
function logout(){
  run(async()=>{await request('logout',{}); user.value=null; go('首页')})
}
function go(name){
  if(!user.value && ['在线刷题','试卷库','错题本','管理后台'].includes(name))return auth(()=>go(name))
  if(name==='管理后台' && !user.value?.admin){error.value='此账号没有后台权限';return}
  history.replaceState(null,'',name==='管理后台'?'#admin':name==='试卷库'?'#papers':location.pathname)
  page.value=name;course.value=null;group.value='全部';quiz.value=null;error.value=''
  window.scrollTo(0,0)
}
function launch(name,exam=false,wrong=false){
  const start=async()=>{
    const questions=await request('questions')
    let items=questions.filter(q=>wrong ? user.value.wrong.includes(q.id) : name==='混合练习' || q.subject===name)
    if(!items.length)throw new Error('暂无可练习的题目')
    if(name==='混合练习'){
      for(let i=items.length-1;i>0;i--){
        const j=Math.floor(Math.random()*(i+1))
        ;[items[i],items[j]]=[items[j],items[i]]
      }
      items=items.slice(0,10)
    }
    quiz.value={title:wrong?'错题重练':name+(exam?' · 模拟小测':''),exam,items}
    window.scrollTo(0,0)
  }
  if(!user.value)return auth(start)
  run(start)
}
function selectCourse(c){
  go('课程中心')
  course.value=c
}
</script>
<template>
<header><div class="wrap bar">
  <button class="brand" :disabled="!!quiz || working" @click="go('首页')">
    <svg viewBox="0 0 44 44" width="40" height="40" aria-hidden="true">
      <circle cx="21" cy="23" r="16" fill="#ff842f"/>
      <g transform="rotate(-28 21 23)" fill="none"><path d="M5 20C-11 31 54 31 37 20" stroke="white" stroke-width="5"/><path d="M5 20C-13 36 56 35 37 20" stroke="#ff842f" stroke-width="3"/></g>
      <path d="M36 0 Q36 7 43 8Q36 9 36 16Q35 9 29 8Q35 7 36 0" fill="#ffb535"/>
    </svg>春考星球
  </button>
  <nav v-if="!quiz && !working"><button v-for="item in nav" :key="item" :class="{current:page===item}" @click="go(item)">{{item}}</button></nav>
  <button v-if="!user" class="primary login" @click="auth()">登录 / 注册</button>
  <div v-else class="account"><span>{{user.name}}</span><button v-if="!quiz && !working" aria-label="退出登录" title="退出登录" @click="logout"><LogOut/></button></div>
</div></header>
<main class="wrap">
  <p v-if="error && !dialog?.open" role="alert" class="error">{{error}}</p>
  <Quiz v-if="quiz" v-bind="quiz" @leave="go('首页')" @refresh="refresh().catch(e=>error=e.message)" @expired="go('首页');user=null;auth()"/>
  <template v-else>
    <Papers v-if="page==='管理后台' || page==='试卷库'" :key="page" :admin="page==='管理后台'" :username="user.name" @working="working=$event" @quick="go('模拟考试')" />
    <section v-if="page==='首页'" class="hero">
      <div class="eyebrow"><span></span> 山东春季高考 · 软件专业</div>
      <h1>今天，从哪一科开始<span>？</span></h1>
      <p v-if="!user">跟着煜奇同学学专业课，语数英也能一起练。</p>
      <p v-else>累计作答 {{user.total}} 次　·　答对 {{user.correct}} 次　·　待复习 {{user.wrong.length}} 题</p>
      <div class="actions">
        <button class="primary" @click="go('试卷库')">{{user?'按年份选卷':'登录选卷练习'}} <ArrowRight/></button>
        <button class="secondary" @click="go('课程中心')"><CirclePlay/> 免费看课</button>
      </div>
      <Orbit/>
    </section>
    <template v-if="['首页','在线刷题','模拟考试'].includes(page)">
      <div class="row section">
        <h2><NotebookPen/>{{page==='模拟考试'?'模拟小测':'科目练习'}}</h2>
        <div class="tabs"><button v-for="name in ['全部','专业课','文化课']" :key="name" :class="{active:name===group}" @click="group=name">{{name}}</button></div>
      </div>
      <p v-if="page!=='首页'" class="hint">{{page==='模拟考试'?'完成全部题目后统一交卷，查看结果与解析。':'逐题提交，答错的题目会自动加入错题本。'}} 基础题库永久免费，目前提供原创样题。</p>
      <div class="grid">
        <button class="subject" v-for="([name,icon,tone],i) in visible" :key="name" @click="launch(name,page==='模拟考试')">
          <i :class="tone"><component :is="icon"/></i>
          <div><strong>{{name==='混合练习' && page==='模拟考试'?'综合小测':name}}</strong>
          <small>{{name==='混合练习'?'全科随机 · 10 题':(subjects.findIndex(s=>s[0]===name)<4?'专业课':'文化课')+' · 4 道样题'}}</small></div>
          <ChevronRight class="chevron"/>
        </button>
      </div>
      <div v-if="page==='首页'" class="free"><LockKeyhole/> 基础题库永久免费，登录后可练习并保存错题</div>
    </template>
    <template v-if="['首页','课程中心'].includes(page) && !course">
      <div class="row section"><h2><Library/>免费课程</h2>
        <button v-if="page==='首页'" class="text" @click="go('课程中心')">全部课程 <ChevronRight/></button>
      </div>
      <p v-if="page==='课程中心'" class="hint">煜奇同学 · 共 121 节视频，选择合集查看 B 站分集。</p>
      <div class="courses">
        <button v-for="c in courses" class="course" :key="c.id" @click="selectCourse(c)">
          <div class="cover" :class="c.tone"><Ring/><b>{{c.short}}</b><span>{{c.tag}}</span><CirclePlay/></div>
          <strong>{{c.name}}</strong>
          <small>煜奇同学　·　{{ c.lessons.length }} 节课</small>
        </button>
      </div>
    </template>
    <section v-if="course" class="list">
      <button class="text" @click="course=null"><ArrowLeft/> 全部课程</button>
      <h2>{{course.name}} · {{course.tag}}</h2>
      <p class="hint">共 {{course.lessons.length}} 节课 · 点击标题前往 B 站播放</p>
      <a v-for="l in course.lessons" :key="l.bvid" :href="l.url" target="_blank" rel="noopener"><CirclePlay/>{{l.title}}<small>{{duration(l.duration_seconds)}}</small><ExternalLink/></a>
    </section>
    <section v-if="page==='错题本' && user" class="list">
      <h2><BookMarked/>我的错题本</h2>
      <p>{{user.wrong.length?'还有 '+user.wrong.length+' 道错题。重练答对后，题目会自动移出。':'暂时没有错题。练习或考试中的错题会收在这里。'}}</p>
      <button class="primary" v-if="user.wrong.length" @click="launch('错题重练',false,true)">错题重练</button>
      <button class="primary" v-else @click="go('在线刷题')">去刷题</button>
    </section>
  </template>
</main>
<footer class="wrap">春考星球　·　由 <a href="https://richardgu.xyz" target="_blank" rel="noopener">煜奇同学</a> 制作</footer>
<dialog ref="dialog" @close="error=''">
  <div class="row"><h2>{{signup?'注册春考星球':'登录春考星球'}}</h2><button aria-label="关闭" @click="dialog.close()"><X/></button></div>
  <p class="hint">{{signup?'邮箱仅用作登录名，无需验证码。':'登录后可免费刷题、参加小测和复习错题。'}}</p>
  <form @submit.prevent="login">
    <label>{{signup?'用户名':'用户名或邮箱'}}<input required v-model.trim="form.name" autocomplete="username" :placeholder="signup?'2–24 位中文、字母、数字、_ 或 -':'请输入用户名或邮箱'"></label>
    <label v-if="signup">邮箱<input type="email" required v-model.trim="form.email" autocomplete="email" placeholder="请输入邮箱"></label>
    <label>密码<input type="password" required minlength="8" v-model="form.password" :autocomplete="signup?'new-password':'current-password'" placeholder="至少 8 位"></label>
    <p class="error" role="alert">{{ error }}</p>
    <button class="primary" :disabled="busy">{{signup?'注册并登录':'登录'}}</button>
  </form>
  <button class="switch" @click="signup=!signup;error=''">{{signup?'已有账号？去登录':'还没有账号？免费注册'}}</button>
</dialog>
</template>
