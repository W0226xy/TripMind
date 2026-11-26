from __future__ import annotations
import asyncio

from datetime import datetime
from typing import TypedDict
from zoneinfo import ZoneInfo

from langgraph.graph import END, StateGraph

from .domain import (
    Clarification,
    ExtractionResult,
    PendingConfirmation,
    ReferencePlan,
    ResponseStrategy,
    TravelRequirements,
    ValueState,
)
from .llm import Extractor
from .tools import ToolQuery, ToolResult, mock_queries, format_results
from .requirements import MergeError, merge_requirements, missing_fields, response_context


class AgentState(TypedDict, total=False):
    tool_results: list
    tool_context: dict
    grounded_answer: str
    request_id: str
    session_id: str
    user_message: str
    requirements: TravelRequirements
    reference_plan: ReferencePlan | None
    recent_messages: list[dict]
    extracted: ExtractionResult
    merged: TravelRequirements
    missing_fields: list[str]
    required_clarifications: list[Clarification]
    optional_fields: list[str]
    pending_confirmations: list[PendingConfirmation]
    next_reference_plan: ReferencePlan | None
    strategy: ResponseStrategy
    answerable: bool
    reply: str
    error: str


def build_graph(extractor: Extractor, timezone_name: str, tools=None):
    async def decide(state: AgentState):
        today=datetime.now(ZoneInfo(timezone_name)).date()
        existing=state.get("pending_confirmations",[])
        if existing and state["user_message"].strip() in {"确认","可以","是的","没问题"}:
            item=existing[0]
            result=ExtractionResult(
                intent="confirm",
                operations=[{"op":"set","field":item.field,"value":item.proposed_value}],
                strategy=ResponseStrategy.MODIFICATION,
                assistant_message="好的，已经按你确认的内容记录下来。",
            )
        else:
            result=await extractor.extract(
                state["user_message"],
                state["requirements"],
                today,
                state.get("recent_messages",[]),
                state.get("reference_plan"),
            )
        if tools and extractor.__class__.__name__ == 'MockExtractor':
            result.tool_queries = mock_queries(state['user_message'], state['requirements'], today)
        if any(q.kind=='route' for q in result.tool_queries):
            result.operations=[op for op in result.operations if op.field not in {'origin','destination','start_date'}]
        touched={op.field for op in result.operations}
        pending=[p for p in existing if p.field not in touched]
        if state['user_message'].strip() in {'取消确认','取消待确认'}: pending=[]
        pending={p.field:p for p in pending + result.pending_confirmations}
        return {
            "extracted":result,
            "pending_confirmations":list(pending.values()),
            "strategy":result.strategy,
            "answerable":result.answerable,
        }

    def merge(state: AgentState):
        try:
            return {"merged":merge_requirements(state["requirements"],state["extracted"])}
        except MergeError as exc:
            return {"merged":state["requirements"],"error":str(exc)}

    def assess(state: AgentState):
        required,optional=response_context(state["extracted"],state["merged"])
        plan=None if state.get("error") else state["extracted"].reference_plan
        if not optional and (plan or state.get("reference_plan")) and not required:
            req=state["merged"]
            if not req.preferences: optional.append("preferences")
            if req.start_date_state==ValueState.UNKNOWN: optional.append("start_date")
            if not req.travelers or req.travelers.total is None: optional.append("travelers")
            if req.budget_state==ValueState.UNKNOWN: optional.append("budget")
        if plan and state["extracted"].strategy in {ResponseStrategy.REFERENCE_PLAN,ResponseStrategy.CONCRETE_PLAN}:
            req=state["merged"]
            if req.destination and plan.destination != req.destination:
                plan=None
            elif req.days and (plan.days != req.days or len(plan.daily) != req.days):
                plan=None
        return {
            "missing_fields":missing_fields(state["merged"]),
            "required_clarifications":required,
            "optional_fields":optional,
            "next_reference_plan":plan,
            "answerable":state["extracted"].answerable and not required,
        }

    async def query_tools(state: AgentState):
        if not tools or state.get('error'): return {'tool_results':[]}
        context=dict(state.get('tool_context') or {})
        text=state['user_message'].strip()
        results=[]
        candidates=context.get('candidates',[])
        if candidates:
            choice=next((p for p in candidates if text in {p.get('id'),p.get('name')}),None)
            if choice:
                context['confirmed']=choice; context['candidates']=[]
                if context.get('pending_route'):
                    q=ToolQuery.model_validate(context.pop('pending_route'))
                    setattr(q,context.pop('candidate_role','origin'),choice['name'])
                    state['extracted'].tool_queries=[q]
                else: results.append(ToolResult(tool='detail',status='success',data=[choice],demo=tools.settings.tools_mode=='mock',notes=['已确认地点，可继续询问从那里出发的路线。']))
        budget=8
        async def call(q):
            nonlocal budget
            budget-=1
            if budget<0: return ToolResult(tool=q.kind,status='invalid',notes=['本轮查询次数已达上限。'])
            return await tools.execute(q,state.get('request_id',''))
        seen_queries=set()
        for original in state['extracted'].tool_queries[:3]:
            signature=original.model_dump_json()
            if signature in seen_queries: continue
            seen_queries.add(signature)
            q=original.model_copy(deep=True)
            if not q.city: q.city=state['merged'].destination or context.get('confirmed',{}).get('city','')
            if q.kind=='nearby':
                q.location=context.get('confirmed',{}).get('location') or ''
            if q.kind=='weather':
                today=datetime.now(ZoneInfo(timezone_name)).date()
                if '今天' in text: q.date=today.isoformat()
                elif '明天' in text:
                    from datetime import timedelta
                    q.date=(today+timedelta(days=1)).isoformat()
            if q.kind=='route':
                endpoints=[]
                for role in ['origin','destination']:
                    name=getattr(q,role)
                    if name in {'那里','从那里','这里'} and context.get('confirmed'): endpoints.append(context['confirmed']); continue
                    if context.get('confirmed',{}).get('name')==name: endpoints.append(context['confirmed']); continue
                    search_city=getattr(q,role+'_city') or q.city
                    found=await call(ToolQuery(kind='places',city=search_city,query=name))
                    exact=[p for p in found.data if p.get('name')==name]
                    if len(exact)==1: endpoints.append(exact[0]); continue
                    if len(found.data)==1: endpoints.append(found.data[0]); continue
                    if found.data:
                        context.update(candidates=found.data,pending_route=q.model_dump(),candidate_role=role)
                        found.status='ambiguous'; found.notes.append('请回复候选地点的完整名称或 ID 后继续路线查询。')
                    results.append(found); break
                if len(endpoints)==2:
                    context['confirmed']=endpoints[1]
                    results.append(await tools.route(q,*endpoints))
            else:
                r=await call(q); results.append(r)
                if q.kind=='weather' and r.status=='invalid' and not q.date:
                    r.notes=['请确认要查询的具体日期（例如本周六或本周日）。']
                if q.kind in {'places','nearby','detail'} and r.data:
                    context['candidates']=r.data
                    if len(r.data)==1: context['confirmed']=r.data[0]
                    else:
                        r.status='ambiguous'
                        r.notes.append('可回复完整地点名称或 ID 确认，查询候选不会自动加入必去地点。')
        unique={}
        import json
        for r in results:
            key=json.dumps([r.tool,r.status,r.data,r.notes],sort_keys=True,ensure_ascii=False)
            if key not in unique: unique[key]=r
        results=list(unique.values())
        answer=''
        if results and hasattr(extractor,'answer_tools') and any(r.status=='success' for r in results):
            answer=await extractor.answer_tools(state['user_message'],results)
        return {'tool_results':results,'tool_context':context,'grounded_answer':answer}

    def respond(state: AgentState):
        if state.get("error"):
            return {"reply":f"这次修改没有保存：{state['error']}。之前记录的内容和参考方案都保持不变。"}
        if state.get('tool_results'):
            evidence=format_results(state['tool_results'])
            answer=state.get('grounded_answer','')
            return {'reply':answer if answer else evidence}
        decision=state["extracted"]
        reply=decision.assistant_message.strip()
        if not reply:
            reply="我可以先根据目前的信息给你一些参考。"
        required=state.get("required_clarifications",[])
        if required and required[0].question not in reply:
            reply=f"{reply}\n\n{required[0].question}"
        pending=state.get("pending_confirmations",[])
        if pending:
            item=pending[0]
            confirmation=f"我暂时把这个表达理解为 {item.proposed_value}，但{item.reason}。请用具体日期确认后我再记录。"
            if confirmation not in reply:
                reply=f"{reply}\n\n{confirmation}"
        return {"reply":reply}

    graph=StateGraph(AgentState)
    graph.add_node("decide",decide)
    graph.add_node("merge",merge)
    graph.add_node("assess",assess)
    graph.add_node("respond",respond)
    async def bounded_tools(state):
        if not tools: return {'tool_results':[]}
        try:
            async with asyncio.timeout(tools.settings.tool_round_timeout_seconds):
                return await query_tools(state)
        except TimeoutError:
            return {'tool_results':[ToolResult(tool='query',status='timeout',notes=['本轮查询超过时间上限，请缩小查询范围后重试。'])]}
    graph.add_node('tools',bounded_tools)
    graph.set_entry_point("decide")
    graph.add_edge("decide","merge")
    graph.add_edge("merge","assess")
    graph.add_edge("assess","tools")
    graph.add_edge('tools','respond')
    graph.add_edge("respond",END)
    return graph.compile()
