import { CheckCircle2, ChevronRight, CircleAlert, MapPin, Sparkles, X } from 'lucide-react'
import type { Requirements, SessionState } from '../types'

const missingLabels:Record<string,string>={destination:'目的地',start_date:'出行日期',days:'旅行天数',travelers:'人数及组成',budget:'总预算',budget_scope:'整次旅行总预算',transport:'出行方式'}
const join=(values:string[]) => values.length ? values.join('、') : '未提供'
const unknown=(value:string|null,state?:string,unspecified='未定') => value || (state==='unspecified' ? unspecified : '未提供')

function rows(r:Requirements) {
  const travelers=r.travelers ? (r.travelers.composition_confirmed ? `成人 ${r.travelers.adults} · 儿童 ${r.travelers.children} · 老人 ${r.travelers.seniors}` : `共 ${r.travelers.total} 人，组成待确认`) : '未提供'
  const budget=r.budget ? `${r.budget.amount.toLocaleString('zh-CN')} 元（${r.budget.scope==='total'?'整次旅行总预算':'每人预算，口径待确认'}）` : (r.budget_state==='unspecified'?'不限':'未提供')
  return [
    ['出发地',r.origin||'未提供'],['目的地',r.destination||'未提供'],['出行日期',unknown(r.start_date,r.start_date_state)],['天数',r.days?`${r.days} 天`:'未提供'],['人数',travelers],['总预算',budget],['出行方式',unknown(r.transport,r.transport_state)],['兴趣偏好',join(r.preferences)],['必去地点',join(r.must_visit)],['排除地点',join(r.excluded_places)],['其他限制',join(r.constraints)],
  ]
}

interface Props { state: SessionState | null; open: boolean; onClose: () => void; onCollapse: () => void }
export function RequirementsPanel({ state, open, onClose, onCollapse }: Props) {
  const status=state ? (state.pending_confirmations.length?'pending':state.required_clarifications.length?'required':state.reference_plan?'reference':'available') : 'available'
  const statusMeta=status==='reference'?{label:'已有参考方案',style:'text-pine-700 bg-pine-50',Icon:Sparkles}:status==='pending'||status==='required'?{label:'有一项需要确认',style:'text-amber-700 bg-amber-50',Icon:CircleAlert}:{label:'可继续交流',style:'text-slate-600 bg-slate-100',Icon:CheckCircle2}
  const Icon=statusMeta.Icon
  return <>
    {open && <button className="fixed inset-0 z-30 bg-black/25 xl:hidden" aria-label="关闭旅行需求" onClick={onClose} />}
    <aside className={`${open?'translate-x-0':'translate-x-full'} fixed inset-y-0 right-0 z-40 flex w-[min(92vw,360px)] flex-col border-l border-slate-200 bg-white transition-transform duration-200 motion-reduce:transition-none xl:static xl:w-80 xl:translate-x-0`}>
      <div className="flex h-16 items-center justify-between border-b border-slate-100 px-5"><div><h2 className="font-semibold text-ink">旅行需求</h2><p className="text-xs text-slate-500">需求摘要，不是已生成行程</p></div><button className="icon-button xl:hidden" onClick={onClose} aria-label="关闭旅行需求"><X size={19}/></button><button className="icon-button hidden xl:grid" onClick={onCollapse} aria-label="收起旅行需求"><ChevronRight size={19}/></button></div>
      <div className="min-h-0 flex-1 overflow-y-auto p-5">
        <div className={`mb-5 inline-flex items-center gap-2 rounded-full px-3 py-1.5 text-sm font-medium ${statusMeta.style}`}><Icon size={16}/>{statusMeta.label}</div>
        {!state ? <p className="text-sm text-slate-500">选择或新建对话后显示需求。</p> : <>
          <dl className="space-y-4">{rows(state.requirements).map(([label,value])=><div key={label}><dt className="mb-1 text-xs font-medium text-slate-500">{label}</dt><dd className={`break-words text-sm leading-6 ${value==='未提供'?'text-slate-400':'text-ink'}`}>{value}</dd></div>)}</dl>
          {state.required_clarifications.length>0 && <section className="mt-7 border-t border-slate-100 pt-5"><h3 className="mb-3 flex items-center gap-2 text-sm font-semibold text-ink"><CircleAlert size={16} className="text-amber-600"/>当前必须确认</h3>{state.required_clarifications.map(item=><div key={item.field} className="rounded-lg bg-amber-50 p-3 text-sm leading-6 text-amber-900"><div>{item.question}</div><div className="mt-1 text-xs text-amber-700">{item.reason}</div></div>)}</section>}
          {state.optional_fields.length>0 && <section className="mt-6 border-t border-slate-100 pt-5"><h3 className="mb-2 text-sm font-semibold text-ink">可选补充</h3><p className="text-sm leading-6 text-slate-500">以后想让建议更贴合，可以再告诉我：{state.optional_fields.map(field=>missingLabels[field]||field).join('、')}。现在不提供也可以继续。</p></section>}
          {state.pending_confirmations.length>0 && <section className="mt-6 rounded-xl border border-amber-200 bg-amber-50 p-3"><h3 className="mb-2 text-sm font-semibold text-amber-800">待确认</h3>{state.pending_confirmations.map((item,index)=><p key={`${item.field}-${index}`} className="text-sm leading-6 text-amber-800"><strong>{missingLabels[item.field]||item.field}：</strong>{item.proposed_value}<br/>{item.reason}</p>)}</section>}
          {state.reference_plan && <section className="mt-7 border-t border-slate-100 pt-5"><div className="mb-3 flex items-center justify-between gap-2"><h3 className="text-sm font-semibold text-ink">参考方案</h3><span className="rounded-full bg-slate-100 px-2 py-1 text-xs text-slate-500">未经实时核验</span></div><div className="space-y-3">{state.reference_plan.daily.map(day=><div key={day.day} className="rounded-lg border border-slate-200 p-3"><div className="text-sm font-medium text-ink">第 {day.day} 天 · {day.title}</div><ul className="mt-2 space-y-1 text-xs leading-5 text-slate-600">{day.activities.map(item=><li key={item}>· {item}</li>)}</ul></div>)}</div></section>}
          <p className="mt-6 text-xs text-slate-400">需求版本 {state.requirements_version}</p>
        </>}
      </div>
    </aside>
  </>
}

export function PanelSummaryButton({ state, onClick }:{state:SessionState|null;onClick:()=>void}) {
  return <button onClick={onClick} className="icon-button" aria-label="打开旅行需求"><MapPin size={18}/><span className="hidden sm:inline">{state?.requirements.destination||'旅行需求'}</span></button>
}
