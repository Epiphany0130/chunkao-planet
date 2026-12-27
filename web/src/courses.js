import Papa from 'papaparse'
import csv from '../../docs/bilibili-courses.csv?raw'
const lessons = Papa.parse(csv.trim(),{header:true,skipEmptyLines:true}).data
export const courses = [
  {id:'9520898',name:'计算机组装与维护',tag:'第六版',short:'PC',tone:'orange'},
  {id:'6726089',name:'PS 图形图像处理',tag:'基础课',short:'Ps',tone:'green'},
  {id:'3249758',name:'计算机组装与维护',tag:'原版',short:'PC',tone:'yellow'}
].map(c=>({...c,lessons:lessons.filter(l=>l.season_id===c.id)}))
export const duration = seconds => Math.floor(seconds/60)+' 分 '+seconds%60+' 秒'
