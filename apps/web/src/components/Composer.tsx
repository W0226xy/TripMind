import { SendHorizonal } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'

interface Props { value: string; disabled: boolean; error: string | null; canRetry: boolean; onChange: (value: string) => void; onSend: () => void; onRetry: () => void }

export function Composer({ value, disabled, error, canRetry, onChange, onSend, onRetry }: Props) {
  const textarea=useRef<HTMLTextAreaElement>(null)
  const [composing,setComposing]=useState(false)
  useEffect(() => {
    const el=textarea.current
    if (!el) return
    el.style.height='0px'; el.style.height=`${Math.min(el.scrollHeight,160)}px`
  },[value])
  const keyDown=(event:React.KeyboardEvent<HTMLTextAreaElement>) => {
    if (event.key==='Enter' && !event.shiftKey && !composing && !event.nativeEvent.isComposing) { event.preventDefault(); onSend() }
  }
  return <div className="shrink-0 bg-white px-3 pb-3 pt-2 sm:px-6 sm:pb-5">
    <div className="mx-auto max-w-3xl">
      {error && <div className="mb-2 flex items-center justify-between gap-3 rounded-lg bg-red-50 px-3 py-2 text-sm text-red-700" role="alert"><span>{error}</span>{canRetry && <button onClick={onRetry} className="shrink-0 font-medium underline underline-offset-2">重试</button>}</div>}
      <div className="flex items-end gap-2 rounded-2xl border border-slate-300 bg-white p-2 shadow-sm focus-within:border-pine-500 focus-within:ring-2 focus-within:ring-pine-100">
        <textarea ref={textarea} value={value} maxLength={4000} rows={1} disabled={disabled} onChange={e=>onChange(e.target.value)} onKeyDown={keyDown} onCompositionStart={()=>setComposing(true)} onCompositionEnd={()=>setComposing(false)} placeholder="描述你的旅行想法……" aria-label="旅行需求消息" className="max-h-40 min-h-11 flex-1 resize-none overflow-y-auto bg-transparent px-2 py-2.5 leading-6 text-ink outline-none placeholder:text-slate-400 disabled:opacity-60" />
        <button onClick={onSend} disabled={disabled || !value.trim()} className="grid h-10 w-10 shrink-0 place-items-center rounded-xl bg-pine-600 text-white hover:bg-pine-700 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-pine-500 focus-visible:ring-offset-2 disabled:bg-slate-200 disabled:text-slate-400" aria-label="发送消息"><SendHorizonal size={19} /></button>
      </div>
      <p className="mt-2 text-center text-xs text-slate-400">Enter 发送 · Shift + Enter 换行 · 最多 4000 字</p>
    </div>
  </div>
}
