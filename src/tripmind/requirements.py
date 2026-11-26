from copy import deepcopy
from datetime import date
from pydantic import TypeAdapter, ValidationError
from .domain import Budget, Clarification, ClearOperation, ExtractionResult, IncrementOperation, ListOperation, RequirementStatus, ResponseStrategy, SetOperation, TravelRequirements, Travelers, ValueState

class MergeError(ValueError): pass

_adapters = {"origin": TypeAdapter(str), "destination": TypeAdapter(str), "start_date": TypeAdapter(date), "days": TypeAdapter(int), "budget": TypeAdapter(Budget), "transport": TypeAdapter(str), "travelers": TypeAdapter(Travelers)}

def merge_requirements(current: TravelRequirements, extracted: ExtractionResult) -> TravelRequirements:
    """Apply a typed patch atomically; current is never mutated on failure."""
    data = deepcopy(current.model_dump(mode="python"))
    try:
        for op in extracted.operations:
            if isinstance(op, SetOperation):
                value = _adapters[op.field].validate_python(op.value)
                if isinstance(value, str):
                    value = value.strip()
                    if not value: raise MergeError("字段内容不能为空")
                data[op.field] = value
                if f"{op.field}_state" in data: data[f"{op.field}_state"] = ValueState.KNOWN
            elif isinstance(op, ClearOperation):
                data[op.field] = None
                if f"{op.field}_state" in data: data[f"{op.field}_state"] = ValueState(op.disposition)
            elif isinstance(op, ListOperation):
                values = [v.strip().replace("这个限制", "") for v in op.values if v.strip()]
                if op.op == "list_add": data[op.field].extend(v for v in values if v not in data[op.field])
                else: data[op.field] = [v for v in data[op.field] if v not in values]
            elif isinstance(op, IncrementOperation):
                kind = op.field.split(".")[1]
                travelers = Travelers.model_validate(data.get("travelers") or {})
                old = getattr(travelers, kind)
                if old is None: raise MergeError(f"尚不知道原有{kind}人数，无法做增量修改")
                payload = travelers.model_dump()
                payload[kind], payload["total"] = old + op.amount, None
                data["travelers"] = payload
        merged = TravelRequirements.model_validate(data)
    except (ValidationError, ValueError, TypeError) as exc:
        if isinstance(exc, MergeError): raise
        text = str(exc)
        if "less than or equal to 5" in text: text = "当前仅支持 1～5 天的旅行"
        elif "greater than 0" in text and "amount" in text: text = "预算必须大于 0"
        elif "至少为 1" in text: text = "出行人数至少为 1"
        else: text = f"需求更新未通过校验：{text.splitlines()[0]}"
        raise MergeError(text) from exc
    merged.status = determine_status(merged)
    return merged

def missing_fields(req: TravelRequirements) -> list[str]:
    missing = []
    if not req.destination: missing.append("destination")
    if req.start_date_state == ValueState.UNKNOWN: missing.append("start_date")
    if req.days is None: missing.append("days")
    if req.travelers is None or req.travelers.total is None or not req.travelers.composition_confirmed: missing.append("travelers")
    if req.budget_state == ValueState.UNKNOWN: missing.append("budget")
    elif req.budget and req.budget.scope == "per_person": missing.append("budget_scope")
    if req.transport_state == ValueState.UNKNOWN: missing.append("transport")
    return missing

def determine_status(req: TravelRequirements) -> RequirementStatus:
    return RequirementStatus.READY if not missing_fields(req) else RequirementStatus.COLLECTING

def response_context(decision: ExtractionResult, req: TravelRequirements) -> tuple[list[Clarification], list[str]]:
    """Separate what blocks this answer from fields that may improve later answers."""
    required=[]
    for item in decision.required_clarifications:
        if item.field == "destination" and req.destination:
            continue
        required.append(item)
    if decision.strategy in {ResponseStrategy.REFERENCE_PLAN, ResponseStrategy.CONCRETE_PLAN} and not req.destination:
        required=[Clarification(field="destination",question="你更想去哪个城市？如果还没想好，我也可以先给你几个方向。",reason="需要目的地才能组织多日参考安排")]
    # One high-value question per turn; pending confirmations are rendered separately.
    required=required[:1]
    known={"destination":bool(req.destination),"start_date":req.start_date_state != ValueState.UNKNOWN,"days":req.days is not None,"travelers":req.travelers is not None and req.travelers.total is not None,"budget":req.budget_state != ValueState.UNKNOWN,"transport":req.transport_state != ValueState.UNKNOWN,"preferences":bool(req.preferences)}
    optional=[]
    for field in decision.optional_fields:
        if field in known and not known[field] and field not in optional and not any(c.field==field for c in required):
            optional.append(field)
    return required,optional[:4]

QUESTIONS = {"destination": "这次想去哪个城市？", "start_date": "计划哪天出发？如果还没决定，也可以说“出发日期未定”。", "days": "准备游玩几天？当前支持 1～5 天。", "travelers": "一共有几位成人、儿童和老人？", "budget": "这次所有人的总预算大约多少？如果不限，也可以直接说明。", "budget_scope": "你说的是每人预算。请确认所有人的整次旅行总预算是多少？", "transport": "主要出行方式是什么？如果未定，也可以直接说明。"}
def next_questions(fields: list[str]) -> list[str]: return [QUESTIONS[f] for f in fields[:2]]

def requirement_summary(req: TravelRequirements) -> str:
    def sv(value, state): return str(value) if value is not None else ("不限/未定" if state == ValueState.UNSPECIFIED else "待补充")
    people = "待补充"
    if req.travelers:
        t = req.travelers
        people = f"成人 {t.adults or 0}、儿童 {t.children or 0}、老人 {t.seniors or 0}" if t.composition_confirmed else f"共 {t.total} 人（组成待确认）"
    budget = sv(None, req.budget_state)
    if req.budget: budget = f"{req.budget.amount} 元（{'总计' if req.budget.scope == 'total' else '每人，总额待确认'}）"
    return "；".join([f"目的地：{req.destination or '待补充'}", f"出发：{sv(req.start_date, req.start_date_state)}", f"天数：{req.days or '待补充'}", f"人数：{people}", f"预算：{budget}", f"交通：{sv(req.transport, req.transport_state)}"])
