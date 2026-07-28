import axios from 'axios'

export const api=axios.create({baseURL:'/api',timeout:30000})

export function notifySuccess(message:string){
  window.dispatchEvent(new CustomEvent('tradeai:notice',{detail:{type:'success',message}}))
}

api.interceptors.request.use(config=>{
  const token=localStorage.getItem('tradeai_token')
  if(token)config.headers.Authorization=`Bearer ${token}`
  return config
})

api.interceptors.response.use(
  response=>response,
  error=>{
    const message=error.response?.data?.message||error.response?.data?.detail||'操作失败，请稍后重试'
    window.dispatchEvent(new CustomEvent('tradeai:notice',{detail:{type:'error',message}}))
    if(error.response?.status===401&&localStorage.getItem('tradeai_token')){
      localStorage.removeItem('tradeai_token')
      localStorage.removeItem('tradeai_auth')
    }
    return Promise.reject(error)
  },
)
