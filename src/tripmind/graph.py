from __future__ import annotations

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
from .requirements import MergeError, merge_requirements, missing_fields, response_context


class AgentState(TypedDict, total=False):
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


def build_graph(extractor: Extractor, timezone_name: str):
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
        return {
            "extracted":result,
            "pending_confirmations":result.pending_confirmations,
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

    def respond(state: AgentState):
        if state.get("error"):
            return {"reply":f"这次修改没有保存：{state['error']}。之前记录的内容和参考方案都保持不变。"}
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
    graph.set_entry_point("decide")
    graph.add_edge("decide","merge")
    graph.add_edge("merge","assess")
    graph.add_edge("assess","respond")
    graph.add_edge("respond",END)
    return graph.compile()
