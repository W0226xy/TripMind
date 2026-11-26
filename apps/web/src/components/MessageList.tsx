import { Check, Copy } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import ReactMarkdown from 'react-markdown'
import remarkGfm from 'remark-gfm'
import type { Message } from '../types'

const toolNames: Record<string,string>={places:'地点查询',nearby:'周边查询',detail:'地点确认',route:'路线查询',weather:'天气查询',search:'公开信息',query:'查询'}
const statusNames: Record<string,string>={success:'查询成功',ambiguous:'请选择地点',empty:'暂无结果',invalid:'需要确认',unavailable:'服务暂不可用',timeout:'查询超时',connection_failed:'连接失败',not_configured:'服务未配置',invalid_output:'数据格式异常',authentication_failed:'认证失败',tool_missing:'工具不可用',rate_limited:'请求受限'}
const suggestions = ['想去苏州玩两天，两个人，预算 2000 元。', '带父母去杭州，想轻松一点。', '帮我整理一下周末南京旅行的需求。']

interface Props { messages: Message[]; loading: boolean; sending: boolean; onSuggestion: (text: string) => void }

export function MessageList({ messages, loading, sending, onSuggestion }: Props) {
  const viewport = useRef<HTMLDivElement>(null)
  const shouldFollow = useRef(true)
  const [copied, setCopied] = useState<string | null>(null)
  useEffect(() => {
    if (shouldFollow.current) viewport.current?.scrollTo({ top: viewport.current.scrollHeight, behavior: 'smooth' })
  }, [messages, sending])
  const trackScroll = () => {
    const el=viewport.current
    if (el) shouldFollow.current=el.scrollHeight-el.scrollTop-el.clientHeight < 120
  }
  const copy = async (message: Message) => {
    await navigator.clipboard.writeText(message.content)
    setCopied(message.request_id); window.setTimeout(() => setCopied(null), 1600)
  }
  return <div ref={viewport} onScroll={trackScroll} className="min-h-0 flex-1 overflow-y-auto scroll-smooth" aria-live="polite">
    {loading ? <div className="grid h-full place-items-center text-slate-500"><span className="loading-dot">正在加载对话</span></div> : messages.length === 0 ?
      <div className="mx-auto flex h-full max-w-2xl flex-col items-center justify-center px-5 py-12 text-center">
        <div className="mb-5 grid h-12 w-12 place-items-center rounded-2xl bg-pine-100 text-pine-700">行</div>
        <h1 className="text-2xl font-semibold tracking-tight text-ink sm:text-3xl">这次想去哪里？</h1>
        <p className="mt-3 max-w-md text-base leading-7 text-slate-600">告诉我目的地、天数、同行人数和预算，我会帮你把旅行需求梳理清楚。</p>
        <div className="mt-8 grid w-full gap-2 sm:grid-cols-3">
          {suggestions.map(text => <button key={text} onClick={() => onSuggestion(text)} className="rounded-xl border border-slate-200 bg-white p-3 text-left text-sm leading-6 text-slate-600 hover:border-pine-300 hover:bg-pine-50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-pine-500">{text}</button>)}
        </div>
      </div> : <div className="mx-auto w-full max-w-3xl px-4 py-6 sm:px-6">
        {messages.map((message, index) => message.role === 'user' ?
          <div key={`${message.request_id}-${index}`} className="mb-7 flex justify-end"><div className="max-w-[85%] whitespace-pre-wrap break-words rounded-2xl rounded-br-md bg-pine-100 px-4 py-3 leading-7 text-ink sm:max-w-[75%]">{message.content}</div></div> :
          <article key={`${message.request_id}-${index}`} className="group mb-8 max-w-full text-ink">
            <div className="markdown-body"><ReactMarkdown remarkPlugins={[remarkGfm]} skipHtml>{message.content}</ReactMarkdown></div>
            {message.tool_results?.map((result,i)=><div key={i} className="mt-3 rounded-lg border border-slate-200 p-3 text-xs text-slate-600"><div>{result.demo?'演示数据 · ':''}{toolNames[result.tool]||'查询'} · {statusNames[result.status]||'暂不可用'} · {/^(https?:)\/\//.test(result.source_url)?<a href={result.source_url} target="_blank" rel="noopener noreferrer" className="underline">{result.source}</a>:result.source}</div><div className="mt-1">查询时间：{new Date(result.queried_at).toLocaleString()} · {result.cached?'缓存命中':'本次查询'}</div>{result.status==='ambiguous'&&<div className="mt-2 flex flex-wrap gap-2">{result.data.map((p,j)=><button key={j} className="rounded border px-2 py-1" onClick={()=>onSuggestion(String(p.name||p.id))}>选择 {String(p.name||p.id)}</button>)}</div>}</div>)}
            <button onClick={() => copy(message)} className="mt-2 inline-flex items-center gap-1.5 rounded-md px-2 py-1 text-xs text-slate-500 opacity-100 hover:bg-slate-100 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-pine-500 sm:opacity-0 sm:group-hover:opacity-100 sm:focus:opacity-100" aria-label="复制助手回复">{copied === message.request_id ? <><Check size={14} />已复制</> : <><Copy size={14} />复制</>}</button>
          </article>)}
        {sending && <div className="mb-8 flex items-center gap-2 text-sm text-slate-500" role="status"><span className="h-2 w-2 animate-pulse rounded-full bg-pine-500 motion-reduce:animate-none" />行知正在理解问题并查询必要信息…</div>}
      </div>}
  </div>
}
