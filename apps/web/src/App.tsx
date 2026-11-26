import { Menu, PanelRightOpen } from 'lucide-react'
import { useCallback, useEffect, useRef, useState } from 'react'
import { ApiError, api } from './api/client'
import { Composer } from './components/Composer'
import { MessageList } from './components/MessageList'
import { PanelSummaryButton, RequirementsPanel } from './components/RequirementsPanel'
import { Sidebar } from './components/Sidebar'
import type { Message, PendingSend, SessionListItem, SessionState } from './types'

const storedId=()=>new URLSearchParams(location.search).get('session')||localStorage.getItem('tripmind_session')
const optimistic=(text:string,requestId:string):Message=>({role:'user',content:text,request_id:requestId,created_at:new Date().toISOString()})
const wait=(milliseconds:number)=>new Promise(resolve=>window.setTimeout(resolve,milliseconds))
const RECOVERY_DELAYS_MS=[0,1_500,3_000,5_000]

export default function App() {
  const [sessions,setSessions]=useState<SessionListItem[]>([])
  const [sessionId,setSessionId]=useState<string|null>(storedId)
  const [session,setSession]=useState<SessionState|null>(null)
  const [messages,setMessages]=useState<Message[]>([])
  const [draft,setDraft]=useState('')
  const [pending,setPending]=useState<PendingSend|null>(null)
  const [loading,setLoading]=useState(true)
  const [sending,setSending]=useState(false)
  const [error,setError]=useState<string|null>(null)
  const [sidebarCollapsed,setSidebarCollapsed]=useState(false)
  const [sidebarOpen,setSidebarOpen]=useState(false)
  const [panelOpen,setPanelOpen]=useState(false)
  const [panelCollapsed,setPanelCollapsed]=useState(false)
  const loadToken=useRef(0)
  const initialized=useRef(false)
  const activeSessionId=useRef<string|null>(sessionId)

  const refreshSessions=useCallback(async()=>{ try { setSessions(await api.listSessions()) } catch { /* current conversation remains usable */ } },[])
  const updateUrl=(id:string,replace=false)=>{
    const url=new URL(location.href); url.searchParams.set('session',id)
    history[replace?'replaceState':'pushState']({},'',url); localStorage.setItem('tripmind_session',id)
  }
  const loadSession=useCallback(async(id:string,fromHistory=false)=>{
    const token=++loadToken.current; activeSessionId.current=id; setSessionId(id); setSending(false); setLoading(true); setError(null); setSidebarOpen(false); setPanelOpen(false)
    try {
      const [nextSession,nextMessages]=await Promise.all([api.getSession(id),api.getMessages(id)])
      if (token!==loadToken.current) return
      setSessionId(id); setSession(nextSession); setMessages(nextMessages); setPending(null)
      localStorage.setItem('tripmind_session',id)
      if (!fromHistory) updateUrl(id)
      await refreshSessions()
    } catch (e) {
      if (token!==loadToken.current) return
      const err=e as ApiError
      if (err.status===404) { activeSessionId.current=null; setSessionId(null); setSession(null); setMessages([]); setError('这个会话已不存在，请新建对话。') }
      else setError(err.message)
    } finally { if(token===loadToken.current)setLoading(false) }
  },[refreshSessions])
  const createSession=useCallback(async()=>{
    if(sending)return
    setLoading(true); setError(null)
    try { const created=await api.createSession(); activeSessionId.current=created.session_id; setSessionId(created.session_id); setSession(created); setMessages([]); setDraft(''); setPending(null); updateUrl(created.session_id); await refreshSessions() }
    catch(e){setError((e as Error).message)} finally{setLoading(false);setSidebarOpen(false)}
  },[sending,refreshSessions])

  useEffect(()=>{
    if(!initialized.current){
      initialized.current=true
      refreshSessions()
      const id=storedId(); if(id) loadSession(id,true); else createSession()
    }
    const pop=()=>{const next=storedId();if(next)loadSession(next,true)}
    addEventListener('popstate',pop);return()=>removeEventListener('popstate',pop)
  // initialization is intentionally one-time
  // eslint-disable-next-line react-hooks/exhaustive-deps
  },[])

  const reconcile=async(id:string,requestId:string)=>{
    const [serverSession,serverMessages]=await Promise.all([api.getSession(id),api.getMessages(id)])
    if(activeSessionId.current!==id)return false
    setSession(serverSession);setMessages(serverMessages)
    return serverMessages.some(message=>message.request_id===requestId && message.role==='assistant')
  }
  const recoverTimedOutRequest=async(id:string,requestId:string)=>{
    for(const delay of RECOVERY_DELAYS_MS){
      if(delay)await wait(delay)
      if(activeSessionId.current!==id)return false
      try { if(await reconcile(id,requestId))return true } catch { /* retry during the recovery window */ }
    }
    return false
  }
  const send=async(retry?:PendingSend)=>{
    if(!sessionId||!session||sending)return
    const text=(retry?.text??draft).trim();if(!text)return
    const requestId=retry?.requestId??crypto.randomUUID();const activeId=sessionId
    setSending(true);setError(null);setPending({text,requestId})
    setMessages(current=>current.some(item=>item.request_id===requestId&&item.role==='user')?current:[...current,optimistic(text,requestId)])
    if(!retry)setDraft('')
    try{
      const response=await api.sendMessage(activeId,text,requestId,session.requirements_version)
      if(activeSessionId.current!==activeId)return
      setMessages(current=>[...current.filter(item=>!(item.request_id===requestId&&item.role==='assistant')), {role:'assistant',content:response.assistant_message,request_id:requestId,created_at:new Date().toISOString()}])
      setMessages(current=>current.map(m=>m.request_id===requestId&&m.role==='assistant'?{...m,tool_results:response.tool_results}:m))
      setSession(response);setPending(null);setDraft('');await refreshSessions()
    }catch(e){
      if(activeSessionId.current!==activeId)return
      const err=e as ApiError
      const recovered=err.timedOut
        ? await recoverTimedOutRequest(activeId,requestId)
        : await reconcile(activeId,requestId).catch(()=>false)
      if(recovered){setPending(null);setDraft('');await refreshSessions();return}
      setDraft(text);setPending({text,requestId});setError(err.timedOut?'等待模型回复超时，服务端暂未保存完整结果。可以使用同一请求安全重试。':err.message)
    }finally{if(activeSessionId.current===activeId)setSending(false)}
  }
  const selectSession=(id:string)=>{if(!sending&&id!==sessionId)loadSession(id)}

  return <div className="flex h-dvh overflow-hidden bg-white text-ink">
    <Sidebar sessions={sessions} currentId={sessionId} collapsed={sidebarCollapsed} mobileOpen={sidebarOpen} disabled={sending} onCollapse={()=>setSidebarCollapsed(v=>!v)} onCloseMobile={()=>setSidebarOpen(false)} onCreate={createSession} onSelect={selectSession}/>
    <main className="flex min-w-0 flex-1 flex-col">
      <header className="flex h-16 shrink-0 items-center justify-between border-b border-slate-100 px-3 sm:px-5">
        <div className="flex items-center gap-2"><button className="icon-button lg:hidden" onClick={()=>setSidebarOpen(true)} aria-label="打开会话侧栏"><Menu size={20}/></button><div><div className="text-sm font-semibold text-ink">{sessions.find(item=>item.session_id===sessionId)?.title||'新对话'}</div><div className="text-xs text-slate-500">旅行需求助手</div></div></div>
        {panelCollapsed ? <button className="icon-button hidden xl:grid" onClick={()=>setPanelCollapsed(false)} aria-label="展开旅行需求"><PanelRightOpen size={19}/></button> : null}
        <div className="xl:hidden"><PanelSummaryButton state={session} onClick={()=>{setPanelCollapsed(false);setPanelOpen(true)}}/></div>
      </header>
      <MessageList messages={messages} loading={loading} sending={sending} onSuggestion={setDraft}/>
      <Composer value={draft} disabled={loading||sending||!sessionId} error={error} canRetry={!!pending&&!sending} onChange={setDraft} onSend={()=>send()} onRetry={()=>pending&&send(pending)}/>
    </main>
    {!panelCollapsed && <RequirementsPanel state={session} open={panelOpen} onClose={()=>setPanelOpen(false)} onCollapse={()=>setPanelCollapsed(true)}/>} 
  </div>
}
