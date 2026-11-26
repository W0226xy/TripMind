import { ChevronLeft, ChevronRight, Compass, MessageSquareText, Plus, X } from 'lucide-react'
import type { SessionListItem } from '../types'

interface Props {
  sessions: SessionListItem[]
  currentId: string | null
  collapsed: boolean
  mobileOpen: boolean
  disabled: boolean
  onCollapse: () => void
  onCloseMobile: () => void
  onCreate: () => void
  onSelect: (id: string) => void
}

export function Sidebar({ sessions, currentId, collapsed, mobileOpen, disabled, onCollapse, onCloseMobile, onCreate, onSelect }: Props) {
  return <>
    {mobileOpen && <button className="fixed inset-0 z-30 bg-black/25 lg:hidden" aria-label="关闭会话侧栏" onClick={onCloseMobile} />}
    <aside className={`${mobileOpen ? 'translate-x-0' : '-translate-x-full'} ${collapsed ? 'lg:w-[72px]' : 'lg:w-64'} fixed inset-y-0 left-0 z-40 flex w-72 flex-col border-r border-slate-200 bg-slate-50 transition-[width,transform] duration-200 motion-reduce:transition-none lg:static lg:translate-x-0`}>
      <div className="flex h-16 items-center gap-3 px-4">
        <span className="grid h-9 w-9 shrink-0 place-items-center rounded-xl bg-pine-600 text-white"><Compass size={20} aria-hidden /></span>
        {!collapsed && <div className="min-w-0 flex-1"><div className="font-semibold text-ink">TripMind</div><div className="text-xs text-slate-500">行知</div></div>}
        <button className="icon-button lg:hidden" onClick={onCloseMobile} aria-label="关闭会话侧栏"><X size={19} /></button>
      </div>
      <div className="px-3 pb-3">
        <button className="flex h-11 w-full items-center justify-center gap-2 rounded-xl border border-slate-300 bg-white px-3 font-medium text-slate-700 hover:bg-slate-100 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-pine-500 disabled:opacity-50" disabled={disabled} onClick={onCreate} aria-label="新建对话">
          <Plus size={18} />{!collapsed && <span>新建对话</span>}
        </button>
      </div>
      <nav className="min-h-0 flex-1 overflow-y-auto px-2" aria-label="历史会话">
        {!collapsed && <p className="px-3 py-2 text-xs font-medium text-slate-500">最近对话</p>}
        <div className="space-y-1">
          {sessions.map(session => <button key={session.session_id} disabled={disabled} onClick={() => onSelect(session.session_id)} title={session.title} className={`flex w-full items-center gap-3 rounded-lg px-3 py-2.5 text-left text-sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-pine-500 disabled:opacity-50 ${currentId === session.session_id ? 'bg-pine-100 text-pine-700' : 'text-slate-600 hover:bg-slate-100'}`}>
            <MessageSquareText size={17} className="shrink-0" />{!collapsed && <span className="truncate">{session.title}</span>}
          </button>)}
          {!collapsed && sessions.length === 0 && <p className="px-3 py-5 text-sm text-slate-500">还没有历史对话</p>}
        </div>
      </nav>
      <div className="hidden border-t border-slate-200 p-3 lg:block">
        <button className="icon-button w-full" onClick={onCollapse} aria-label={collapsed ? '展开会话侧栏' : '收起会话侧栏'}>{collapsed ? <ChevronRight size={19} /> : <><ChevronLeft size={19} /><span className="ml-2">收起侧栏</span></>}</button>
      </div>
    </aside>
  </>
}
