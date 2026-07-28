import {useEffect,useMemo,useRef,useState} from 'react'
import {NavLink,Route,Routes,useNavigate,useParams} from 'react-router-dom'
import {
  AlertTriangle,Boxes,ChevronRight,CircleDollarSign,Download,FileSpreadsheet,Inbox,
  LayoutDashboard,Menu,PackageSearch,Search,Settings,Sparkles,UploadCloud,Users
} from 'lucide-react'
import {api} from './api'
import {CRMCustomers,CustomerDetail} from './crm'
import {SalesCopilotDashboard} from './sales-copilot'
import {RevenueDashboard} from './revenue'
import {NotFoundPage,OnboardingGate,SettingsPage} from './settings'

type DashboardData={today_inquiries:number;pending_quotes:number;customers:number;quoted_value:number}
type Customer={id:number;company_name:string;country:string;contact_name:string;email:string}
type Inquiry={id:number;subject:string;original_content:string;extracted_data:Record<string,unknown>;status:string;ai_reply:string|null;created_at:string;customer:Customer}
type Product={id:number;product_name:string;product_code:string;material:string;specification:string;price:number;moq:number;lead_time:string}
type Quote={id:number;inquiry_id:number;product_id:number;quantity:number;unit_price:number;total_price:number;currency:string;status:string;delivery_time:string}
type DocumentRow={id:number;filename:string;content_type:string;size_bytes:number;product_code:string|null;status:string;embedding_model:string;chunk_count:number;created_at:string;updated_at:string}
type KnowledgeStats={document_count:number;chunk_count:number;last_updated_at:string|null;embedding_model:string;vector_store:string;vector_store_status:string}
type Source={filename:string;page:string|null;chunk_text:string}
type Match={product_id:number|null;product_code:string|null;match_score:number;sources:Source[]}
type AIStatus={mode:'mock'|'real';provider:string;model:string;embedding_model:string;configured:boolean}

const emptyDashboard:DashboardData={today_inquiries:0,pending_quotes:0,customers:0,quoted_value:0}
const emptyStats:KnowledgeStats={document_count:0,chunk_count:0,last_updated_at:null,embedding_model:'未初始化',vector_store:'未初始化',vector_store_status:'unavailable'}

function Logo(){return <div className="flex items-center gap-2 text-xl font-semibold"><span className="grid h-9 w-9 place-items-center rounded-xl bg-brand text-white"><Sparkles size={18}/></span>Trade<span className="text-brand">AI</span></div>}
function Empty({text}:{text:string}){return <div className="p-12 text-center text-sm text-slate-400">{text}</div>}
function ErrorBox({message}:{message:string}){return <div className="rounded-xl border border-rose-200 bg-rose-50 p-4 text-sm text-rose-700">{message}</div>}
function PageTitle({title,desc,action}:{title:string;desc:string;action?:React.ReactNode}){return <div className="flex flex-wrap items-end justify-between gap-4"><div><h1 className="text-3xl font-semibold">{title}</h1><p className="mt-2 text-sm text-slate-500">{desc}</p></div>{action}</div>}

function EnvironmentBar(){
  const [ai,setAI]=useState<AIStatus|null>(null);const [health,setHealth]=useState<Record<string,string>|null>(null);const [failed,setFailed]=useState(false)
  useEffect(()=>{Promise.all([api.get<AIStatus>('/ai/status'),api.get('/health/ready')]).then(([a,h])=>{setAI(a.data);setHealth(h.data)}).catch(()=>setFailed(true))},[])
  if(failed)return <div className="border-b bg-rose-50 px-4 py-2 text-xs text-rose-700 md:px-8">环境状态加载失败，请检查 API 和登录状态。</div>
  const labels=[
    ai?.mode==='real'?(ai.configured?'真实 AI':'真实 AI 未配置'):'Mock AI',
    health?.environment==='demo'?'演示数据':'真实业务数据',
    health?.email==='configured'?'邮箱已配置':'邮箱未配置',
    health?.vector_store==='ok'?'RAG 已连接':'RAG 未初始化',
  ]
  return <div className="flex flex-wrap gap-2 border-b bg-slate-50 px-4 py-2 text-[11px] md:px-8">{labels.map((x,i)=><span key={x} className={`rounded-full px-2.5 py-1 ${i===0&&ai?.mode==='mock'?'bg-amber-100 text-amber-800':'bg-white text-slate-500'}`}>{x}</span>)}<span className="ml-auto text-slate-400">AI 输出需人工审核</span></div>
}

function Shell(){
  const [open,setOpen]=useState(false)
  const nav=[['/','工作台',LayoutDashboard],['/inquiries','询盘管理',Inbox],['/products','产品知识库',Boxes],['/quotations','报价管理',FileSpreadsheet],['/customers','客户管理',Users],['/copilot','Sales Copilot',Sparkles],['/revenue','Revenue Engine',CircleDollarSign],['/settings','系统设置',Settings]] as const
  return <div className="min-h-screen bg-[#f6f7f4] text-ink"><aside className={`fixed inset-y-0 left-0 z-40 w-[248px] border-r bg-white px-4 py-5 transition lg:translate-x-0 ${open?'translate-x-0':'-translate-x-full'}`}><div className="px-2"><Logo/></div><nav className="mt-10 space-y-1">{nav.map(([to,label,Icon])=><NavLink key={to} to={to} end={to==='/'} onClick={()=>setOpen(false)} className={({isActive})=>`flex items-center gap-3 rounded-xl px-3 py-2.5 text-sm font-medium ${isActive?'bg-mint text-brand':'text-slate-600 hover:bg-slate-50'}`}><Icon size={18}/>{label}</NavLink>)}</nav><div className="absolute inset-x-4 bottom-4 rounded-xl bg-ink p-4 text-xs leading-5 text-white/65"><b className="text-[#70ddb2]">可审计 AI 工作流</b><p className="mt-1">结果基于当前企业数据生成，仅供业务人员审核。</p></div></aside>{open&&<button className="fixed inset-0 z-30 bg-black/20 lg:hidden" onClick={()=>setOpen(false)}/>}<div className="lg:pl-[248px]"><header className="flex h-16 items-center border-b bg-white px-4 md:px-8"><button className="mr-3 lg:hidden" onClick={()=>setOpen(true)}><Menu/></button><Logo/><span className="ml-auto text-xs text-slate-400">Enterprise Trial</span></header><EnvironmentBar/><GlobalNotifications/><OnboardingGate/><main className="p-4 md:p-8"><Routes><Route index element={<Dashboard/>}/><Route path="/inquiries" element={<InquiryList/>}/><Route path="/inquiries/:id" element={<InquiryDetail/>}/><Route path="/products" element={<Knowledge/>}/><Route path="/quotations" element={<Quotations/>}/><Route path="/customers" element={<CRMCustomers/>}/><Route path="/customers/:id" element={<CustomerDetail/>}/><Route path="/copilot" element={<SalesCopilotDashboard/>}/><Route path="/revenue" element={<RevenueDashboard/>}/><Route path="/settings" element={<SettingsPage/>}/><Route path="*" element={<NotFoundPage/>}/></Routes></main></div></div>
}

function Dashboard(){
  const nav=useNavigate();const [data,setData]=useState(emptyDashboard);const [recent,setRecent]=useState<Inquiry[]>([]);const [error,setError]=useState('')
  useEffect(()=>{Promise.all([api.get<DashboardData>('/dashboard'),api.get<Inquiry[]>('/inquiries')]).then(([d,i])=>{setData(d.data);setRecent(i.data.slice(0,5))}).catch(()=>setError('无法加载 Dashboard，请检查 API 与登录状态。'))},[])
  const metrics=[['今日询盘',data.today_inquiries,Inbox],['待处理报价',data.pending_quotes,FileSpreadsheet],['客户数量',data.customers,Users],['报价金额',`$${data.quoted_value.toLocaleString()}`,CircleDollarSign]] as const
  return <div className="mx-auto max-w-[1360px]"><PageTitle title="业务工作台" desc="所有指标均来自当前登录用户的实时业务数据。"/>{error&&<div className="mt-5"><ErrorBox message={error}/></div>}<div className="mt-6 grid gap-4 sm:grid-cols-2 xl:grid-cols-4">{metrics.map(([label,value,Icon])=><div className="card p-5" key={label}><div className="flex justify-between"><div><p className="text-sm text-slate-500">{label}</p><p className="mt-2 text-3xl font-semibold">{value}</p></div><span className="grid h-10 w-10 place-items-center rounded-xl bg-mint text-brand"><Icon size={19}/></span></div></div>)}</div><section className="card mt-5 overflow-hidden"><div className="section-head"><div><h2>最新询盘</h2><p>仅显示当前用户可访问的数据</p></div></div>{recent.length?recent.map(row=><button key={row.id} onClick={()=>nav(`/inquiries/${row.id}`)} className="flex w-full items-center gap-3 border-t px-5 py-4 text-left hover:bg-slate-50"><div className="min-w-0 flex-1"><b className="text-sm">{row.customer.company_name}</b><p className="truncate text-xs text-slate-500">{row.subject}</p></div><span className="badge bg-slate-50 text-slate-600">{row.status}</span><ChevronRight size={16}/></button>):<Empty text="暂无询盘数据"/>}</section></div>
}

function InquiryList(){
  const nav=useNavigate();const [rows,setRows]=useState<Inquiry[]>([]);const [q,setQ]=useState('');const [error,setError]=useState('')
  useEffect(()=>{api.get<Inquiry[]>('/inquiries').then(r=>setRows(r.data)).catch(()=>setError('询盘加载失败。'))},[])
  const visible=useMemo(()=>rows.filter(x=>`${x.customer.company_name} ${x.subject}`.toLowerCase().includes(q.toLowerCase())),[rows,q])
  return <div className="mx-auto max-w-[1360px]"><PageTitle title="询盘管理" desc="上传或同步后的真实客户询盘。"/><div className="mt-5">{error&&<ErrorBox message={error}/>}</div><section className="card mt-5 overflow-hidden"><div className="relative border-b p-4"><Search className="absolute left-7 top-6 text-slate-400" size={17}/><input className="field pl-10" value={q} onChange={e=>setQ(e.target.value)} placeholder="搜索公司或主题"/></div>{visible.length?visible.map(x=><button key={x.id} onClick={()=>nav(`/inquiries/${x.id}`)} className="flex w-full items-center border-b px-5 py-4 text-left hover:bg-slate-50"><div className="flex-1"><b>{x.customer.company_name}</b><p className="mt-1 text-xs text-slate-500">{x.subject}</p></div><span className="text-xs text-slate-400">{new Date(x.created_at).toLocaleString('zh-CN')}</span><ChevronRight size={16}/></button>):<Empty text="暂无询盘"/>}</section></div>
}

function InquiryDetail(){
  const {id}=useParams()
  const [item,setItem]=useState<Inquiry|null>(null)
  const [matches,setMatches]=useState<Match[]>([])
  const [quote,setQuote]=useState<Quote|null>(null)
  const [error,setError]=useState('')
  const [busy,setBusy]=useState('')
  const [reply,setReply]=useState('')
  const [tone,setTone]=useState<'formal'|'concise'|'follow_up'>('formal')
  const load=async()=>{
    try{
      const [inquiryResponse,quotationResponse]=await Promise.all([
        api.get<Inquiry>(`/inquiries/${id}`),
        api.get<Quote[]>('/quotations'),
      ])
      setItem(inquiryResponse.data)
      setReply(inquiryResponse.data.ai_reply||'')
      const current=quotationResponse.data
        .filter(row=>row.inquiry_id===Number(id))
        .sort((left,right)=>right.id-left.id)[0]??null
      setQuote(current)
    }catch{setError('询盘不存在、加载失败或无权访问。')}
  }
  useEffect(()=>{void load()},[id])
  const analyze=async()=>{
    setBusy('analyze');setError('')
    try{
      const {data}=await api.post(`/inquiries/${id}/analyze`,{})
      setMatches(data.matches)
      await load()
    }catch{setError('AI 或 RAG 分析失败，系统没有生成替代结果。')}
    finally{setBusy('')}
  }
  const generateQuote=async()=>{
    setBusy('quote');setError('')
    try{
      const {data}=await api.post<Quote>(`/quotations/generate/${id}`)
      setQuote(data)
      setItem(current=>current?{...current,status:'quoted'}:current)
    }catch{setError('报价生成失败。请确认知识库存在与询盘产品匹配的真实资料。')}
    finally{setBusy('')}
  }
  const downloadQuote=async(quoteId:number)=>{
    setBusy('download');setError('')
    try{
      const {data,headers}=await api.get(`/quotations/${quoteId}/excel`,{responseType:'blob'})
      const url=URL.createObjectURL(data)
      const link=document.createElement('a')
      link.href=url
      link.download=headers['content-disposition']?.match(/filename="?([^"]+)/)?.[1]||`TradeAI-Quotation-${quoteId}.xlsx`
      link.click()
      URL.revokeObjectURL(url)
    }catch{setError('报价单下载失败。')}
    finally{setBusy('')}
  }
  const email=async()=>{
    setBusy('email');setError('')
    try{
      const {data}=await api.post(`/inquiries/${id}/email`,{tone})
      setReply(data.reply)
      setItem(current=>current?{...current,status:data.status}:current)
    }catch{setError('邮件生成失败，系统没有返回模板或静态替代数据。')}
    finally{setBusy('')}
  }
  const confirmSent=async()=>{
    if(!confirm('请仅在你已通过 Gmail 或其他外部邮箱实际发送后确认。'))return
    setBusy('confirm');setError('')
    try{
      const {data}=await api.post(`/inquiries/${id}/email/confirm-sent`)
      setItem(current=>current?{...current,status:data.status}:current)
    }catch{setError('发送状态确认失败。')}
    finally{setBusy('')}
  }
  if(!item)return <div>{error?<ErrorBox message={error}/>:<Empty text="正在加载询盘..."/>}</div>
  const analysis=item.extracted_data
  return <div className="mx-auto max-w-[1360px]">
    <PageTitle title={item.subject} desc={`${item.customer.company_name} · ${item.customer.contact_name}`}/>
    {error&&<div className="mt-4"><ErrorBox message={error}/></div>}
    <div className="mt-5 grid gap-5 xl:grid-cols-2">
      <section className="card p-6">
        <h2 className="font-semibold">客户原始邮件</h2>
        <p className="mt-5 whitespace-pre-line text-sm leading-7 text-slate-600">{item.original_content}</p>
      </section>
      <section className="card p-6">
        <div className="flex items-center justify-between gap-3">
          <h2 className="font-semibold">结构化 AI 分析</h2>
          <button onClick={()=>void analyze()} disabled={!!busy} className="primary">{busy==='analyze'?'分析中...':'运行分析'}</button>
        </div>
        {Object.keys(analysis).length
          ?<pre className="mt-4 overflow-auto rounded-xl bg-slate-50 p-4 text-xs">{JSON.stringify(analysis,null,2)}</pre>
          :<Empty text="尚未分析，缺失字段将保持 null。"/>}
        <div className="mt-5">
          <h3 className="text-sm font-semibold">RAG 匹配与来源</h3>
          {matches.length?matches.map((m,i)=><div key={`${m.product_code}-${i}`} className="mt-3 rounded-xl border p-4">
            <div className="flex justify-between text-sm"><b>{m.product_code||'未关联产品'}</b><span>{(m.match_score*100).toFixed(1)}%</span></div>
            {m.sources.map((s,j)=><div className="mt-3 rounded-lg bg-slate-50 p-3 text-xs" key={j}>
              <b>{s.filename} · {s.page||'文档'}</b>
              <p className="mt-1 leading-5 text-slate-500">{s.chunk_text}</p>
            </div>)}
          </div>):<p className="mt-3 text-xs text-slate-400">点击“运行分析”获取可引用的真实知识库来源。</p>}
        </div>
        <div className="mt-5 rounded-xl border border-emerald-100 bg-emerald-50 p-4">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div>
              <h3 className="text-sm font-semibold">正式报价</h3>
              {quote?<p className="mt-1 text-xs text-slate-600">QT-{quote.id} · {quote.quantity} pcs · {quote.currency} {quote.unit_price}/pc · 总额 {quote.currency} {quote.total_price}</p>:<p className="mt-1 text-xs text-slate-500">报价仅使用当前用户的产品和 RAG 匹配结果。</p>}
            </div>
            <div className="flex gap-2">
              {!quote&&<button onClick={()=>void generateQuote()} disabled={!!busy||!Object.keys(analysis).length} className="primary"><FileSpreadsheet size={16}/>{busy==='quote'?'生成中...':'生成报价'}</button>}
              {quote&&<button onClick={()=>void downloadQuote(quote.id)} disabled={!!busy} className="secondary"><Download size={16}/>{busy==='download'?'下载中...':'下载 Excel'}</button>}
            </div>
          </div>
        </div>
        <div className="mt-5 flex flex-wrap gap-2">
          <select className="field w-auto" value={tone} onChange={event=>setTone(event.target.value as typeof tone)}>
            <option value="formal">正式商务风</option>
            <option value="concise">简洁报价风</option>
            <option value="follow_up">跟进邮件风</option>
          </select>
          <button onClick={()=>void email()} disabled={!!busy} className="secondary">{busy==='email'?'生成中...':'生成英文回复'}</button>
          {reply&&item.status!=='replied'&&<button onClick={()=>void confirmSent()} disabled={!!busy} className="primary">{busy==='confirm'?'确认中...':'确认已通过外部邮箱发送'}</button>}
        </div>
        <p className="mt-2 text-xs text-slate-400">TradeAI 只生成草稿，不会自动发送邮件；确认操作会写入 CRM 和审计日志。</p>
        {reply&&<pre className="mt-4 whitespace-pre-wrap rounded-xl bg-sky-50 p-4 text-xs leading-5">{reply}</pre>}
      </section>
    </div>
  </div>
}

function Knowledge(){
  const fileRef=useRef<HTMLInputElement>(null);const [documents,setDocuments]=useState<DocumentRow[]>([]);const [products,setProducts]=useState<Product[]>([]);const [selectedProductCode,setSelectedProductCode]=useState('');const [stats,setStats]=useState(emptyStats);const [error,setError]=useState('');const [uploading,setUploading]=useState(false);const [query,setQuery]=useState('');const [matches,setMatches]=useState<Match[]>([])
  const load=()=>Promise.all([api.get<DocumentRow[]>('/knowledge/documents'),api.get<KnowledgeStats>('/knowledge/stats'),api.get<Product[]>('/products')]).then(([d,s,p])=>{setDocuments(d.data);setStats(s.data);setProducts(p.data);setSelectedProductCode(current=>current||p.data[0]?.product_code||'')}).catch(()=>setError('知识库数据加载失败。'))
  useEffect(()=>{void load()},[])
  const upload=async(file:File)=>{setUploading(true);setError('');const form=new FormData();form.append('file',file);if(selectedProductCode)form.append('product_code',selectedProductCode);try{await api.post('/knowledge/documents',form,{headers:{'Content-Type':'multipart/form-data'}});await load()}catch{setError('文档解析或向量入库失败，没有生成伪成功数据。')}finally{setUploading(false);if(fileRef.current)fileRef.current.value=''}}
  const remove=async(id:number)=>{if(!confirm('删除文档会同步删除所有 Chunk，确认继续？'))return;try{await api.delete(`/knowledge/documents/${id}`);await load()}catch{setError('删除失败。')}}
  const search=async()=>{setError('');try{const {data}=await api.post('/knowledge/search',{query,limit:5});setMatches(data.matches)}catch{setError('语义检索失败。')}}
  return <div className="mx-auto max-w-[1360px]"><PageTitle title="产品知识库" desc="真实解析、切片、Embedding、向量检索和来源引用。" action={<div className="flex flex-wrap gap-2"><select className="field w-auto" value={selectedProductCode} onChange={event=>setSelectedProductCode(event.target.value)}><option value="">不关联产品（仅检索）</option>{products.map(product=><option value={product.product_code} key={product.id}>{product.product_code} · {product.product_name}</option>)}</select><input ref={fileRef} type="file" className="hidden" accept=".pdf,.docx,.xlsx" onChange={e=>e.target.files?.[0]&&void upload(e.target.files[0])}/><button className="primary" disabled={uploading} onClick={()=>fileRef.current?.click()}><UploadCloud size={16}/>{uploading?'正在索引...':'上传资料'}</button></div>}/>{error&&<div className="mt-5"><ErrorBox message={error}/></div>}<div className="mt-5 grid gap-4 md:grid-cols-4">{[['文档数',stats.document_count],['Chunk 数',stats.chunk_count],['Embedding',stats.embedding_model],['向量库',`${stats.vector_store} · ${stats.vector_store_status}`]].map(([k,v])=><div className="card p-5" key={k}><p className="text-xs text-slate-400">{k}</p><b className="mt-2 block break-all text-lg">{v}</b></div>)}</div><div className="mt-5 grid gap-5 xl:grid-cols-[1fr_1fr]"><section className="card overflow-hidden"><div className="section-head"><div><h2>已索引文档</h2><p>最近更新：{stats.last_updated_at?new Date(stats.last_updated_at).toLocaleString('zh-CN'):'暂无'}</p></div></div>{documents.length?documents.map(d=><div className="flex items-center gap-3 border-t p-4" key={d.id}><PackageSearch className="text-brand"/><div className="min-w-0 flex-1"><b className="text-sm">{d.filename}</b><p className="text-xs text-slate-400">{d.product_code||'未关联产品'} · {d.chunk_count} chunks · {d.embedding_model}</p></div><button onClick={()=>void remove(d.id)} className="text-xs text-rose-600">删除</button></div>):<Empty text="尚未上传产品文档"/>}</section><section className="card p-5"><h2 className="font-semibold">语义检索测试</h2><div className="mt-4 flex gap-2"><input className="field" value={query} onChange={e=>setQuery(e.target.value)} placeholder="例如：Aluminum 6061 bracket"/><button className="primary" disabled={query.trim().length<2} onClick={()=>void search()}>检索</button></div>{matches.length?matches.map((m,i)=><div className="mt-4 rounded-xl border p-4" key={i}><div className="flex justify-between text-sm"><b>{m.product_code||'未关联产品'}</b><span>{(m.match_score*100).toFixed(1)}%</span></div>{m.sources.map((s,j)=><p className="mt-2 text-xs leading-5 text-slate-500" key={j}><b>{s.filename} / {s.page||'文档'}：</b>{s.chunk_text}</p>)}</div>):<Empty text="输入客户需求以验证真实向量检索来源"/>}</section></div><section className="card mt-5 overflow-hidden"><div className="section-head"><div><h2>当前用户产品</h2><p>产品与知识文档均按用户隔离</p></div></div>{products.length?<div className="overflow-x-auto"><table className="w-full"><thead><tr><th>编码</th><th>产品</th><th>材料</th><th>基础价</th><th>MOQ</th></tr></thead><tbody>{products.map(p=><tr key={p.id}><td>{p.product_code}</td><td><b>{p.product_name}</b></td><td>{p.material}</td><td>${p.price}</td><td>{p.moq}</td></tr>)}</tbody></table></div>:<Empty text="暂无产品数据"/>}</section></div>
}

function Quotations(){
  const [rows,setRows]=useState<Quote[]>([]);const [error,setError]=useState('')
  useEffect(()=>{api.get<Quote[]>('/quotations').then(r=>setRows(r.data)).catch(()=>setError('报价加载失败。'))},[])
  return <div className="mx-auto max-w-[1360px]"><PageTitle title="报价管理" desc="报价数据来自当前用户的真实业务记录。"/>{error&&<div className="mt-5"><ErrorBox message={error}/></div>}<section className="card mt-5 overflow-hidden">{rows.length?<div className="overflow-x-auto"><table className="w-full"><thead><tr><th>ID</th><th>询盘</th><th>数量</th><th>单价</th><th>总额</th><th>状态</th></tr></thead><tbody>{rows.map(q=><tr key={q.id}><td>QT-{q.id}</td><td>#{q.inquiry_id}</td><td>{q.quantity}</td><td>{q.currency} {q.unit_price}</td><td>{q.currency} {q.total_price}</td><td>{q.status}</td></tr>)}</tbody></table></div>:<Empty text="暂无报价记录"/>}</section></div>
}

function Login({onLogin}:{onLogin:()=>void}){
  const [busy,setBusy]=useState(false);const [error,setError]=useState('')
  const submit=async(e:React.FormEvent<HTMLFormElement>)=>{e.preventDefault();setBusy(true);setError('');const form=new FormData(e.currentTarget);try{const {data}=await api.post('/auth/login',{email:form.get('email'),password:form.get('password')});localStorage.setItem('tradeai_token',data.access_token);localStorage.setItem('tradeai_auth','1');onLogin()}catch{setError('登录失败，请检查账号、密码和 API 状态。')}finally{setBusy(false)}}
  return <div className="grid min-h-screen bg-[#f6f7f4] lg:grid-cols-2"><div className="hidden bg-ink p-14 text-white lg:flex lg:flex-col"><Logo/><div className="my-auto max-w-xl"><p className="text-sm text-[#70ddb2]">AI 外贸业务自动化平台</p><h1 className="mt-6 text-5xl font-semibold leading-tight">从询盘到报价，<br/>保持可控与可追溯。</h1><p className="mt-6 leading-7 text-white/60">基于当前企业数据进行文档检索与 AI 生成；实际效果取决于资料质量和模型配置，所有输出需人工审核。</p></div><p className="text-xs text-white/30">© 2026 TradeAI · Enterprise Trial</p></div><div className="grid place-items-center p-6"><form onSubmit={submit} className="w-full max-w-[420px]"><Logo/><h2 className="mt-10 text-3xl font-semibold">登录 TradeAI</h2><p className="mt-2 text-sm text-slate-500">Demo 账号只在 DEMO_MODE=true 时提供预置数据。</p><label className="label mt-8">工作邮箱</label><input name="email" className="field" defaultValue="demo@tradeai.com" type="email"/><label className="label mt-4">密码</label><input name="password" className="field" defaultValue="demo123" type="password"/>{error&&<div className="mt-4"><ErrorBox message={error}/></div>}<button disabled={busy} className="primary mt-6 w-full justify-center py-3">{busy?'正在登录...':'登录工作台'}</button></form></div></div>
}

function GlobalNotifications(){
  const [notice,setNotice]=useState<{type:string;message:string}|null>(null)
  useEffect(()=>{const listener=(event:Event)=>{setNotice((event as CustomEvent).detail);setTimeout(()=>setNotice(null),4200)};window.addEventListener('tradeai:notice',listener);return()=>window.removeEventListener('tradeai:notice',listener)},[])
  return notice?<div className={`fixed right-5 top-24 z-[80] max-w-sm rounded-xl border px-4 py-3 text-sm shadow ${notice.type==='success'?'border-emerald-200 bg-emerald-50 text-emerald-800':'border-rose-200 bg-rose-50 text-rose-800'}`}>{notice.message}</div>:null
}

export default function App(){const [auth,setAuth]=useState(()=>localStorage.getItem('tradeai_auth')==='1'&&!!localStorage.getItem('tradeai_token'));return auth?<Shell/>:<Login onLogin={()=>setAuth(true)}/>}
