import {useEffect,useState} from 'react'
import {Check,Mail,RefreshCw,Sparkles} from 'lucide-react'
import {api} from './api'

type Customer={id:number;company_name:string;contact_name:string;opportunity_score:number;opportunity_level:string}
type Task={id:number;customer_id:number;task_type:string;priority:string;content:string;status:string;due_date:string;customer:Customer|null}
type Draft={subject:string;content:string;purpose:string}

export function SalesCopilotDashboard(){
  const [tasks,setTasks]=useState<Task[]>([]);const [error,setError]=useState('');const [busy,setBusy]=useState(false);const [draft,setDraft]=useState<Draft|null>(null)
  const load=async()=>{try{const {data}=await api.get<Task[]>('/sales/tasks');setTasks(data)}catch{setTasks([]);setError('销售任务加载失败，未显示演示任务。')}}
  useEffect(()=>{void load()},[])
  const run=async()=>{setBusy(true);setError('');try{await api.post('/sales/copilot/run');await load()}catch{setError('Sales Copilot 扫描失败。')}finally{setBusy(false)}}
  const update=async(task:Task,status:'DONE'|'IGNORED')=>{try{await api.patch(`/sales/tasks/${task.id}`,{status});await load()}catch{setError('任务状态更新失败。')}}
  const write=async(task:Task)=>{if(!task.customer)return;try{const {data}=await api.post<Draft>(`/customers/${task.customer.id}/follow-up-email`,{purpose:'quotation_follow_up'});setDraft(data)}catch{setError('邮件生成失败，未回退到静态模板。')}}
  return <div className="mx-auto max-w-[1360px]"><div className="flex justify-between"><div><p className="text-sm font-medium text-brand">AI SALES COPILOT</p><h1 className="mt-1 text-3xl font-semibold">每日销售行动</h1><p className="mt-2 text-sm text-slate-500">基于当前用户 CRM 数据扫描并生成任务。</p></div><button onClick={()=>void run()} className="primary"><RefreshCw size={16} className={busy?'animate-spin':''}/>运行扫描</button></div>{error&&<div className="mt-5 rounded-xl bg-rose-50 p-4 text-sm text-rose-700">{error}</div>}<section className="card mt-5 overflow-hidden"><div className="section-head"><div><h2>销售任务</h2><p>{tasks.filter(x=>x.status==='TODO').length} 项待处理</p></div></div>{tasks.length?tasks.map(t=><div className="flex flex-wrap items-center gap-4 border-t p-5" key={t.id}><span className="rounded-lg bg-slate-100 px-2 py-1 text-xs">{t.priority}</span><div className="flex-1"><b className="text-sm">{t.customer?.company_name||`客户 #${t.customer_id}`}</b><p className="mt-1 text-xs text-slate-500">{t.content}</p></div><button onClick={()=>void write(t)} className="secondary"><Mail size={14}/>写邮件</button>{t.status==='TODO'&&<><button onClick={()=>void update(t,'DONE')} className="primary"><Check size={14}/>完成</button><button onClick={()=>void update(t,'IGNORED')} className="text-xs text-slate-400">忽略</button></>}</div>):<div className="p-12 text-center text-sm text-slate-400">暂无销售任务</div>}</section>{draft&&<section className="card mt-5 p-5"><div className="flex gap-2"><Sparkles className="text-brand"/><h2 className="font-semibold">AI 邮件草稿（需人工审核）</h2></div><b className="mt-4 block text-sm">{draft.subject}</b><pre className="mt-3 whitespace-pre-wrap rounded-xl bg-slate-50 p-4 text-xs leading-5">{draft.content}</pre></section>}</div>
}
