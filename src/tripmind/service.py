import asyncio, json, logging, time
from collections import defaultdict
from datetime import datetime, timezone
from uuid import uuid4
from sqlalchemy import select, update
from sqlalchemy.exc import SQLAlchemyError
from .db import Database, Message, RequirementVersion, SessionRecord, load_reference_plan, load_requirements, ordered_messages
from .domain import Clarification, PendingConfirmation, ReferencePlan, ResponseStrategy, TravelRequirements
from .llm import ModelError
from .requirements import missing_fields
from .schemas import MessageResponse, MessageView, SessionListItem, SessionView

logger=logging.getLogger("tripmind")
class NotFoundError(Exception): pass
class ConflictError(Exception): pass
class PersistenceError(Exception): pass

class SessionService:
    def __init__(self, database: Database, graph):
        self.database,self.graph=database,graph
        self._locks: dict[str,asyncio.Lock]=defaultdict(asyncio.Lock)
    def create(self):
        session_id=uuid4().hex
        with self.database.session() as db:
            row=SessionRecord(id=session_id); db.add(row); db.commit()
        return SessionView(session_id=session_id,requirements=TravelRequirements(),missing_fields=missing_fields(TravelRequirements()),status="collecting",requirements_version=0,pending_confirmations=[],response_strategy="general",answerable=True,required_clarifications=[],optional_fields=[],reference_plan=None)
    def get(self, session_id):
        with self.database.session() as db:
            row=db.get(SessionRecord,session_id)
            if not row: raise NotFoundError()
            req=load_requirements(row)
            pending=[PendingConfirmation.model_validate(x) for x in json.loads(row.pending_json)]
            required=[Clarification.model_validate(x) for x in json.loads(row.required_clarifications_json or "[]")]
            return SessionView(session_id=session_id,requirements=req,missing_fields=missing_fields(req),status=req.status,requirements_version=row.requirements_version,pending_confirmations=pending,response_strategy=row.last_strategy,answerable=row.answerable,required_clarifications=required,optional_fields=json.loads(row.optional_fields_json or "[]"),reference_plan=load_reference_plan(row))
    def list(self, limit: int, offset: int):
        with self.database.session() as db:
            rows=db.scalars(select(SessionRecord).order_by(SessionRecord.updated_at.desc()).limit(limit).offset(offset)).all()
            return [SessionListItem(session_id=row.id,title=self._title(load_requirements(row)),status=load_requirements(row).status,updated_at=row.updated_at,requirements_version=row.requirements_version) for row in rows]
    @staticmethod
    def _title(req: TravelRequirements) -> str:
        if not req.destination: return "新对话"
        numerals={1:"一",2:"二",3:"三",4:"四",5:"五"}
        return f"{req.destination}{numerals.get(req.days,str(req.days))}日游" if req.days else f"{req.destination}旅行"
    def messages(self,session_id):
        with self.database.session() as db:
            if not db.get(SessionRecord,session_id): raise NotFoundError()
            return [MessageView(role=m.role,content=m.content,request_id=m.request_id,created_at=m.created_at,tool_results=json.loads(m.response_json or '{}').get('tool_results',[])) for m in ordered_messages(db,session_id)]
    async def submit(self,session_id,message,request_id,expected_version=None):
        started=time.perf_counter()
        async with self._locks[session_id]:
            with self.database.session() as db:
                row=db.get(SessionRecord,session_id)
                if not row: raise NotFoundError()
                prior=db.scalar(select(Message).where(Message.session_id==session_id,Message.request_id==request_id,Message.role=="assistant"))
                if prior: return MessageResponse.model_validate_json(prior.response_json)
                if expected_version is not None and expected_version != row.requirements_version: raise ConflictError(f"版本冲突：当前版本为 {row.requirements_version}")
                current=load_requirements(row)
                revision=row.revision
                tool_context=json.loads(row.tool_context_json or '{}')
                current_plan=load_reference_plan(row)
                existing_pending=[PendingConfirmation.model_validate(x) for x in json.loads(row.pending_json)]
                history=[{"role":item.role,"content":item.content} for item in ordered_messages(db,session_id)[-8:]]
            try:
                state=await self.graph.ainvoke({"session_id":session_id,"request_id":request_id,"tool_context":tool_context,"user_message":message,"requirements":current,"reference_plan":current_plan,"recent_messages":history,"pending_confirmations":existing_pending})
            except ModelError as exc:
                logger.error("message_failed request_id=%s session_id=%s stage=model error_type=%s elapsed_ms=%d",request_id,session_id,type(exc).__name__,int((time.perf_counter()-started)*1000))
                raise
            next_plan=state.get("next_reference_plan") or current_plan
            if next_plan and state.get("next_reference_plan"):
                if current_plan and state["strategy"]==ResponseStrategy.MODIFICATION:
                    next_plan.plan_id=current_plan.plan_id
                next_plan.source_request_id=request_id
            response=MessageResponse(session_id=session_id,assistant_message=state["reply"],requirements=state["merged"],missing_fields=state["missing_fields"],pending_confirmations=state.get("pending_confirmations",[]),status=state["merged"].status,requirements_version=0,response_strategy=state["strategy"],answerable=state["answerable"],required_clarifications=state.get("required_clarifications",[]),optional_fields=state.get("optional_fields",[]),reference_plan=next_plan)
            try:
                with self.database.session() as db:
                    updated=db.execute(update(SessionRecord).where(SessionRecord.id==session_id,SessionRecord.revision==revision).values(revision=revision+1))
                    if updated.rowcount!=1:
                        db.rollback()
                        prior=db.scalar(select(Message).where(Message.session_id==session_id,Message.request_id==request_id,Message.role=='assistant'))
                        if prior: return MessageResponse.model_validate_json(prior.response_json)
                        raise ConflictError('会话已被另一个请求更新，请刷新后重试。')
                    row=db.get(SessionRecord,session_id)
                    if not row: raise NotFoundError()
                    changed=state["merged"].model_dump(mode="json") != current.model_dump(mode="json")
                    if changed:
                        row.requirements_version += 1; row.requirements_json=state["merged"].model_dump_json()
                        db.add(RequirementVersion(session_id=session_id,version=row.requirements_version,requirements_json=row.requirements_json))
                    row.pending_json=json.dumps([p.model_dump(mode="json") for p in state.get("pending_confirmations",[])],ensure_ascii=False)
                    if state.get("next_reference_plan"):
                        row.reference_plan_json=next_plan.model_dump_json()
                    row.last_strategy=str(state["strategy"])
                    row.answerable=state["answerable"]
                    row.required_clarifications_json=json.dumps([item.model_dump(mode="json") for item in state.get("required_clarifications",[])],ensure_ascii=False)
                    row.optional_fields_json=json.dumps(state.get("optional_fields",[]),ensure_ascii=False)
                    row.updated_at=datetime.now(timezone.utc)
                    row.tool_context_json=json.dumps(state.get('tool_context',tool_context),ensure_ascii=False)
                    response.tool_results=[r.model_dump(mode='json') for r in state.get('tool_results',[])]
                    response.requirements_version=row.requirements_version
                    db.add(Message(session_id=session_id,request_id=request_id,role="user",content=message))
                    db.add(Message(session_id=session_id,request_id=request_id,role="assistant",content=response.assistant_message,response_json=response.model_dump_json()))
                    db.commit()
            except SQLAlchemyError as exc:
                logger.error("message_failed request_id=%s session_id=%s stage=save error_type=%s elapsed_ms=%d",request_id,session_id,type(exc).__name__,int((time.perf_counter()-started)*1000))
                raise PersistenceError("数据库写入失败，需求未保存") from exc
            logger.info("message_completed request_id=%s session_id=%s stage=save elapsed_ms=%d",request_id,session_id,int((time.perf_counter()-started)*1000))
            return response
