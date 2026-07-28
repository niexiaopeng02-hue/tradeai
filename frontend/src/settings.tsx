import { useEffect, useMemo, useRef, useState } from 'react'
import {
  AlertTriangle, Building2, Check, ChevronRight, Download, FileUp, HeartPulse,
  KeyRound, Loader2, Mail, RefreshCw, RotateCcw, Settings2, ShieldCheck,
  Sparkles, UploadCloud, X
} from 'lucide-react'
import { api, notifySuccess } from './api'

type SettingsResponse = {
  values: Record<string, string | number | boolean | null>
  sensitive_configured: Record<string, boolean>
}
type AuditLog = {
  id: number; action: string; resource_type: string; resource_id?: number
  user_id?: number; ip_address?: string; created_at: string
}
type Health = {
  status: string; database: string; vector_store: string; llm: string
  email: string; file_storage: string; migration_version: string
}
type AIStatus = {
  mode: 'mock' | 'real'; provider: string; model: string
  embedding_model: string; configured: boolean
}
type EmailAccount = {
  id: number; provider: string; email: string; status: string
  last_sync_at: string | null; last_error: string | null
}

const defaults = {
  company_name: '', logo_url: '', default_currency: 'USD',
  default_payment_term: 'T/T 30% deposit', default_delivery_time: '20-25 days',
  quote_validity_days: 30, default_email_signature: '', minimum_margin_percent: 18,
  ai_mode: 'mock', ai_model: 'gpt-4o-mini', ai_api_key: ''
}

export function SettingsPage() {
  const [form, setForm] = useState<Record<string, string | number | boolean>>(defaults)
  const [configured, setConfigured] = useState(false)
  const [health, setHealth] = useState<Health | null>(null)
  const [runtimeAI, setRuntimeAI] = useState<AIStatus | null>(null)
  const [emailAccounts, setEmailAccounts] = useState<EmailAccount[]>([])
  const [emailBusy, setEmailBusy] = useState(false)
  const [logs, setLogs] = useState<AuditLog[]>([])
  const [loading, setLoading] = useState(true)
  const [saving, setSaving] = useState(false)
  const [resetText, setResetText] = useState('')
  const [resetting, setResetting] = useState(false)
  const productInput = useRef<HTMLInputElement>(null)
  const customerInput = useRef<HTMLInputElement>(null)

  const load = async () => {
    setLoading(true)
    try {
      const [settings, status, aiStatus, emailStatus, audit] = await Promise.all([
        api.get<SettingsResponse>('/settings'), api.get<Health>('/health/ready'),
        api.get<AIStatus>('/ai/status'),
        api.get<EmailAccount[]>('/email/status'),
        api.get<AuditLog[]>('/audit-logs?limit=20')
      ])
      setForm({
        ...defaults, ...settings.data.values,
        ai_mode: aiStatus.data.mode, ai_model: aiStatus.data.model,
        minimum_margin_percent: Number(settings.data.values.minimum_margin_rate ?? 0.18) * 100
      })
      setConfigured(Boolean(settings.data.sensitive_configured.ai_api_key) || aiStatus.data.configured)
      setHealth(status.data)
      setRuntimeAI(aiStatus.data)
      setEmailAccounts(emailStatus.data)
      setLogs(audit.data)
    } finally { setLoading(false) }
  }
  useEffect(() => {
    const result = new URLSearchParams(window.location.search).get('gmail')
    if (result) {
      const messages: Record<string, string> = {
        connected: 'Gmail 已成功绑定',
        denied: '你已取消 Gmail 授权',
        invalid: 'Gmail 授权回调无效，请重新绑定',
        token_exchange: 'OAuth Token 交换失败，请检查客户端密钥和回调 URI',
        api_access: 'Gmail API 无权访问，请确认 Gmail API 已启用',
        provider_unavailable: '暂时无法连接 Google OAuth 服务，请稍后重试',
        error: 'Gmail 授权未完成，请检查 OAuth 配置',
      }
      window.dispatchEvent(new CustomEvent('tradeai:notice', {detail: {
        type: result === 'connected' ? 'success' : 'error',
        message: messages[result] ?? messages.error,
      }}))
      window.history.replaceState({}, '', '/settings')
    }
    void load()
  }, [])
  const set = (key: string, value: string | number | boolean) =>
    setForm(current => ({...current, [key]: value}))

  const save = async () => {
    setSaving(true)
    try {
      const payload: Record<string, string | number | boolean> = {
        ...form, minimum_margin_rate: Number(form.minimum_margin_percent) / 100
      }
      delete payload.minimum_margin_percent
      if (!payload.ai_api_key) delete payload.ai_api_key
      const {data} = await api.patch<SettingsResponse>('/settings', payload)
      setConfigured(Boolean(data.sensitive_configured.ai_api_key))
      setForm({...defaults, ...data.values, minimum_margin_percent: Number(data.values.minimum_margin_rate ?? 0.18) * 100})
      notifySuccess('企业配置已保存')
    } finally { setSaving(false) }
  }
  const upload = async (kind: 'products' | 'customers', file?: File) => {
    if (!file) return
    const body = new FormData()
    body.append('file', file)
    const {data} = await api.post(`/import/${kind}`, body)
    notifySuccess(`导入完成：成功 ${data.success_count} 条，失败 ${data.failed_count} 条`)
  }
  const download = async (kind: string) => {
    const {data, headers} = await api.get(`/export/${kind}`, {responseType: 'blob'})
    const url = URL.createObjectURL(data)
    const link = document.createElement('a')
    link.href = url
    link.download = headers['content-disposition']?.match(/filename="?([^"]+)/)?.[1] || `${kind}.xlsx`
    link.click()
    URL.revokeObjectURL(url)
  }
  const resetDemo = async () => {
    if (resetText !== 'RESET') return
    setResetting(true)
    try {
      const {data} = await api.post('/demo/reset')
      notifySuccess(`演示数据已恢复：${data.customers} 个客户，${data.products} 个产品`)
      setResetText('')
      await load()
    } finally { setResetting(false) }
  }
  const connectGmail = async () => {
    setEmailBusy(true)
    try {
      const {data} = await api.get<{authorization_url: string}>('/email/oauth/gmail/start')
      window.location.assign(data.authorization_url)
    } finally { setEmailBusy(false) }
  }
  const syncGmail = async (accountId: number) => {
    setEmailBusy(true)
    try {
      const {data} = await api.post('/email/sync', {account_id: accountId})
      if (data.ai_analysis_pending > 0) {
        window.dispatchEvent(new CustomEvent('tradeai:notice', {detail: {
          type: 'error',
          message: `邮件已同步，新建 ${data.inquiries_created} 条询盘，过滤 ${data.messages_filtered} 封非询盘；${data.ai_analysis_pending} 条待 AI 分析`,
        }}))
      } else {
        notifySuccess(`Gmail 同步完成：获取 ${data.messages_fetched} 封，新建 ${data.inquiries_created} 条询盘，过滤 ${data.messages_filtered} 封非询盘`)
      }
      await load()
    } finally { setEmailBusy(false) }
  }

  if (loading) return <LoadingState label="正在加载配置中心…"/>
  return <div className="mx-auto max-w-[1280px]">
    <div className="flex flex-wrap items-end justify-between gap-4">
      <div><p className="text-sm font-medium text-brand">PRODUCT DELIVERY</p><h1 className="mt-1 text-3xl font-semibold">企业配置中心</h1><p className="mt-2 text-sm text-slate-500">管理试用环境、业务默认值、AI 模式与数据交付。</p></div>
      <button onClick={save} disabled={saving} className="primary">{saving?<Loader2 className="animate-spin" size={17}/>:<Check size={17}/>}保存配置</button>
    </div>
    {health&&<section className={`mt-6 flex flex-wrap items-center gap-4 rounded-2xl border p-4 ${health.status==='healthy'?'border-emerald-200 bg-emerald-50':'border-amber-200 bg-amber-50'}`}>
      <HeartPulse size={21} className={health.status==='healthy'?'text-emerald-700':'text-amber-700'}/>
      <div className="mr-auto"><p className="text-sm font-semibold">系统状态：{health.status==='healthy'?'运行正常':'需要检查'}</p><p className="mt-1 text-xs text-slate-500">迁移 {health.migration_version} · 数据库 {health.database} · 向量库 {health.vector_store}</p></div>
      {[['LLM',health.llm],['邮箱 OAuth',health.email],['文件存储',health.file_storage]].map(([key,value])=><span key={key} className="rounded-lg bg-white/70 px-3 py-2 text-xs"><b>{key}</b> · {value}</span>)}
    </section>}
    <div className="mt-5 grid gap-5 xl:grid-cols-2">
      <SettingsSection icon={Building2} title="企业与报价默认值" desc="用于报价单和商务邮件的统一配置">
        <Field label="企业名称" value={form.company_name} onChange={value=>set('company_name',value)}/>
        <Field label="Logo URL" value={form.logo_url} onChange={value=>set('logo_url',value)}/>
        <div className="grid gap-3 sm:grid-cols-2">
          <Field label="默认币种" value={form.default_currency} onChange={value=>set('default_currency',value)}/>
          <Field label="报价有效期（天）" type="number" value={form.quote_validity_days} onChange={value=>set('quote_validity_days',Number(value))}/>
          <Field label="默认付款条件" value={form.default_payment_term} onChange={value=>set('default_payment_term',value)}/>
          <Field label="默认交期" value={form.default_delivery_time} onChange={value=>set('default_delivery_time',value)}/>
          <Field label="最低毛利率（%）" type="number" value={form.minimum_margin_percent} onChange={value=>set('minimum_margin_percent',Number(value))}/>
        </div>
        <label className="label">默认邮件签名</label>
        <textarea className="field min-h-24 resize-y" value={String(form.default_email_signature||'')} onChange={event=>set('default_email_signature',event.target.value)}/>
      </SettingsSection>
      <SettingsSection icon={Sparkles} title="AI 模型配置" desc="试用默认使用 Mock，真实密钥不会回显">
        {runtimeAI&&<div className="mb-4 rounded-xl bg-slate-50 p-3 text-xs text-slate-600">
          当前运行：<b>{runtimeAI.mode==='real'?'Real AI':'Mock AI'}</b> · {runtimeAI.model} · Embedding {runtimeAI.embedding_model}
        </div>}
        <label className="label">运行模式</label>
        <div className="mb-4 grid grid-cols-2 gap-3">{[['mock','Mock 安全演示'],['real','Real AI 接口']].map(([value,label])=><button key={value} onClick={()=>set('ai_mode',value)} className={`rounded-xl border p-4 text-left text-sm ${form.ai_mode===value?'border-brand bg-mint text-brand':'border-slate-200'}`}><b>{label}</b><p className="mt-1 text-xs opacity-70">{value==='mock'?'无需 API Key，结果稳定':'使用 OpenAI 兼容接口'}</p></button>)}</div>
        <Field label="模型名称" value={form.ai_model} onChange={value=>set('ai_model',value)}/>
        <label className="label mt-4">API Key</label>
        <div className="relative"><KeyRound className="absolute left-3 top-3 text-slate-400" size={17}/><input type="password" className="field pl-10" value={String(form.ai_api_key||'')} placeholder={configured?'已安全配置，留空表示不修改':'仅在 Real 模式填写'} onChange={event=>set('ai_api_key',event.target.value)}/></div>
        <p className="mt-2 text-xs text-slate-400">密钥加密存储；API 响应、审计日志和前端均不返回明文。</p>
      </SettingsSection>
      <SettingsSection icon={Mail} title="Gmail 邮箱接入" desc="只读同步收件箱，不会自动发送或删除邮件">
        {emailAccounts.length?emailAccounts.map(account=><div key={account.id} className="mb-3 rounded-xl border p-4">
          <div className="flex flex-wrap items-center gap-3">
            <div className="mr-auto"><b className="text-sm">{account.email}</b><p className="mt-1 text-xs text-slate-400">状态：{account.status} · 最近同步：{account.last_sync_at?formatDate(account.last_sync_at):'尚未同步'}</p></div>
            <button disabled={emailBusy} onClick={()=>void syncGmail(account.id)} className="secondary"><RefreshCw size={15}/>{emailBusy?'同步中...':'同步邮件'}</button>
          </div>
          {account.last_error&&<p className="mt-3 rounded-lg bg-rose-50 p-2 text-xs text-rose-700">{account.last_error}</p>}
        </div>):<div className="mb-4 rounded-xl bg-slate-50 p-4 text-sm text-slate-500">尚未绑定 Gmail。授权后仅读取 INBOX，用于创建客户和询盘。</div>}
        <button disabled={emailBusy} onClick={()=>void connectGmail()} className="primary"><Mail size={16}/>{emailBusy?'正在连接...':emailAccounts.length?'重新授权 Gmail':'连接 Gmail'}</button>
        <p className="mt-3 text-xs text-slate-400">需要在 Google Cloud 启用 Gmail API，并将 TradeAI 账号加入 OAuth 测试用户。</p>
      </SettingsSection>
      <SettingsSection icon={FileUp} title="数据导入与导出" desc="批量迁移产品、客户与业务记录">
        <input ref={productInput} className="hidden" type="file" accept=".xlsx" onChange={event=>void upload('products',event.target.files?.[0])}/>
        <input ref={customerInput} className="hidden" type="file" accept=".xlsx,.csv" onChange={event=>void upload('customers',event.target.files?.[0])}/>
        <div className="grid gap-3 sm:grid-cols-2">
          <button className="secondary justify-center py-4" onClick={()=>productInput.current?.click()}><UploadCloud size={17}/>导入产品 Excel</button>
          <button className="secondary justify-center py-4" onClick={()=>customerInput.current?.click()}><UploadCloud size={17}/>导入客户 Excel/CSV</button>
        </div>
        <p className="mt-5 text-xs font-semibold uppercase tracking-wider text-slate-400">导出业务数据</p>
        <div className="mt-3 flex flex-wrap gap-2">{['customers','inquiries','quotations','tasks','audit-logs'].map(kind=><button key={kind} onClick={()=>void download(kind)} className="secondary"><Download size={15}/>{kind}</button>)}</div>
      </SettingsSection>
      <SettingsSection icon={RotateCcw} title="演示环境重置" desc="仅 DEMO_MODE=true 且管理员可执行">
        <div className="rounded-xl border border-rose-200 bg-rose-50 p-4"><div className="flex gap-3"><AlertTriangle className="shrink-0 text-rose-600" size={20}/><p className="text-sm text-rose-800">将清除当前演示业务数据并重新生成客户、产品、询盘、报价和任务；用户账号不会删除。</p></div></div>
        <label className="label mt-4">二次确认：输入 RESET</label>
        <div className="flex gap-2"><input className="field" value={resetText} onChange={event=>setResetText(event.target.value)} placeholder="RESET"/><button disabled={resetText!=='RESET'||resetting} onClick={resetDemo} className="inline-flex shrink-0 items-center gap-2 rounded-xl bg-rose-600 px-4 text-sm font-medium text-white disabled:opacity-40">{resetting?<Loader2 className="animate-spin" size={16}/>:<RotateCcw size={16}/>}重置</button></div>
      </SettingsSection>
    </div>
    <section className="card mt-5 overflow-hidden">
      <div className="section-head"><div><h2>最近审计日志</h2><p>只读记录 · 普通用户无法修改或删除</p></div><ShieldCheck className="text-brand" size={20}/></div>
      {logs.length===0?<EmptyState label="暂无审计记录"/>:<div className="overflow-x-auto"><table className="w-full min-w-[760px]"><thead><tr><th>时间</th><th>操作</th><th>资源</th><th>资源 ID</th><th>用户</th><th>IP</th></tr></thead><tbody>{logs.map(log=><tr key={log.id}><td>{formatDate(log.created_at)}</td><td><b>{log.action}</b></td><td>{log.resource_type}</td><td>{log.resource_id??'—'}</td><td>{log.user_id??'系统'}</td><td>{log.ip_address||'—'}</td></tr>)}</tbody></table></div>}
    </section>
  </div>
}

export function OnboardingGate() {
  const [state, setState] = useState<SettingsResponse | null>(null)
  const [closed, setClosed] = useState(false)
  const steps = useMemo(()=>[
    ['填写企业信息','在设置中心保存公司名称和报价默认值'],
    ['导入产品表','上传产品 Excel，建立可报价的产品库'],
    ['连接邮件','绑定 Gmail / Outlook，或继续使用模拟邮箱'],
    ['处理首封询盘','检查 AI 结构化分析与产品匹配'],
    ['生成首份报价','审核报价版本并导出正式报价单'],
    ['查看 Sales Copilot','按优先级完成今日销售行动']
  ],[])
  const current = Number(state?.values.onboarding_step||1)
  useEffect(()=>{api.get<SettingsResponse>('/onboarding').then(response=>setState(response.data)).catch(()=>setClosed(true))},[])
  if (!state || closed || state.values.onboarding_completed || state.values.onboarding_skipped) return null
  const update = async (payload: Record<string, boolean|number>) => {
    const {data} = await api.patch<SettingsResponse>('/onboarding', payload)
    setState(data)
    if (payload.onboarding_completed || payload.onboarding_skipped) setClosed(true)
  }
  return <div className="fixed inset-0 z-[70] grid place-items-center bg-ink/55 p-4 backdrop-blur-sm"><div className="w-full max-w-2xl overflow-hidden rounded-3xl bg-white shadow-2xl">
    <div className="bg-ink p-6 text-white"><div className="flex items-start justify-between"><div><p className="text-xs font-semibold tracking-[.16em] text-[#70ddb2]">WELCOME TO TRADEAI</p><h2 className="mt-2 text-2xl font-semibold">6 步完成首次配置</h2><p className="mt-2 text-sm text-white/60">清晰的试用路径，任何步骤都可稍后继续。</p></div><button aria-label="跳过引导" onClick={()=>void update({onboarding_skipped:true})}><X/></button></div><div className="mt-5 h-2 overflow-hidden rounded-full bg-white/10"><div className="h-full rounded-full bg-[#70ddb2] transition-all" style={{width:`${current/steps.length*100}%`}}/></div></div>
    <div className="p-6"><p className="text-xs font-semibold text-brand">第 {current} / {steps.length} 步</p><h3 className="mt-2 text-xl font-semibold">{steps[current-1][0]}</h3><p className="mt-2 text-sm text-slate-500">{steps[current-1][1]}</p>
      <div className="mt-6 grid gap-2 sm:grid-cols-2">{steps.map(([title],index)=><div key={title} className={`flex items-center gap-2 rounded-xl px-3 py-2 text-xs ${index+1===current?'bg-mint font-semibold text-brand':index+1<current?'text-emerald-600':'text-slate-400'}`}>{index+1<current?<Check size={14}/>:<span className="grid h-5 w-5 place-items-center rounded-full border">{index+1}</span>}{title}</div>)}</div>
      <div className="mt-7 flex items-center justify-between"><button className="text-sm text-slate-400" onClick={()=>void update({onboarding_skipped:true})}>跳过引导</button><button className="primary" onClick={()=>void update(current===steps.length?{onboarding_completed:true}:{onboarding_step:current+1})}>{current===steps.length?'完成引导':'下一步'}<ChevronRight size={16}/></button></div>
    </div>
  </div></div>
}

function SettingsSection({icon:Icon,title,desc,children}:{icon:typeof Settings2,title:string,desc:string,children:React.ReactNode}) {
  return <section className="card p-5"><div className="mb-5 flex items-center gap-3"><span className="grid h-10 w-10 place-items-center rounded-xl bg-mint text-brand"><Icon size={19}/></span><div><h2 className="font-semibold">{title}</h2><p className="mt-1 text-xs text-slate-400">{desc}</p></div></div>{children}</section>
}
function Field({label,value,onChange,type='text'}:{label:string,value:unknown,onChange:(value:string)=>void,type?:string}) {
  return <div className="mb-4"><label className="label">{label}</label><input className="field" type={type} value={String(value??'')} onChange={event=>onChange(event.target.value)}/></div>
}
function LoadingState({label}:{label:string}) { return <div className="grid min-h-[50vh] place-items-center text-sm text-slate-500"><div className="text-center"><Loader2 className="mx-auto mb-3 animate-spin text-brand"/>{label}</div></div> }
function EmptyState({label}:{label:string}) { return <div className="p-12 text-center text-sm text-slate-400">{label}</div> }
function formatDate(value:string) { return new Intl.DateTimeFormat('zh-CN',{dateStyle:'medium',timeStyle:'short'}).format(new Date(value)) }

export function NotFoundPage() {
  return <div className="grid min-h-[65vh] place-items-center text-center"><div><p className="text-7xl font-semibold text-brand/20">404</p><h1 className="mt-4 text-2xl font-semibold">页面不存在</h1><p className="mt-2 text-sm text-slate-500">请检查链接，或从左侧导航返回业务页面。</p><a href="/" className="primary mt-5">返回工作台</a></div></div>
}
