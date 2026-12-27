export async function request(path, body) {
  const response = await fetch('/api/' + path, body instanceof FormData ? {
    method:'POST', headers:{'X-Planet-Upload':'1'},body
  } : body !== undefined ? {
    method:'POST', headers:{'Content-Type':'application/json'},body:JSON.stringify(body)
  } : {cache:'no-store'})
  const messages = {
    400: '请检查用户名、邮箱格式和密码长度（8 位起，最多 72 字节）',
    401: path === 'login' ? '账号或密码不正确' : '登录已过期，请重新登录',
    409: '用户名或邮箱已被注册'
  }
  if(path.includes('papers'))Object.assign(messages,{
    400:'请检查 PDF、题数、分值及答案格式，不能提交全空答卷',
    403:'需要管理员权限',404:'试卷未发布或已下架',409:'原卷重复、同年同科卷名重复，或试卷状态已变化',
    413:'文件过大，单份 PDF 限 40 MB'
  })
  if(!response.ok) throw Object.assign(new Error(messages[response.status] || '服务暂时不可用，请稍后再试'),{status:response.status})
  const data = await response.text()
  return data ? JSON.parse(data) : null
}
