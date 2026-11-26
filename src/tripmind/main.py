import logging, re
from contextlib import asynccontextmanager
from pathlib import Path
from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from .config import Settings, get_settings
from .db import Database
from .graph import build_graph
from .llm import ModelError, create_extractor
from .tools import ToolService
from .mcp_client import SecretFilter
from .schemas import MessageResponse, MessageView, SessionListItem, SessionView, SubmitMessage
from .service import ConflictError, NotFoundError, PersistenceError, SessionService

SESSION_RE=re.compile(r"^[a-f0-9]{32}$")
def create_app(settings: Settings | None=None) -> FastAPI:
    settings=settings or get_settings()
    logging.basicConfig(level=settings.log_level,format="%(asctime)s %(levelname)s %(name)s %(message)s")
    # Provider GET URLs contain API credentials; never log the HTTP client URL.
    logging.getLogger('httpx').setLevel(logging.WARNING)
    logging.getLogger('httpcore').setLevel(logging.WARNING)
    for handler in logging.getLogger().handlers:
        handler.addFilter(SecretFilter(settings))
    database=Database(settings.database_url)
    extractor=create_extractor(settings)
    graph=build_graph(extractor,settings.user_timezone,ToolService(settings))
    service=SessionService(database,graph)
    @asynccontextmanager
    async def lifespan(app): database.create_all(); yield
    app=FastAPI(title=settings.app_name,lifespan=lifespan)
    app.state.service=service; app.state.settings=settings

    @app.exception_handler(NotFoundError)
    async def not_found(_,exc): return JSONResponse(status_code=404,content={"detail":"会话不存在"})
    @app.exception_handler(ConflictError)
    async def conflict(_,exc): return JSONResponse(status_code=409,content={"detail":str(exc)})
    @app.exception_handler(ModelError)
    async def model_error(_,exc): return JSONResponse(status_code=502,content={"detail":str(exc)})
    @app.exception_handler(PersistenceError)
    async def persistence_error(_,exc): return JSONResponse(status_code=503,content={"detail":str(exc)})
    def valid(session_id):
        if not SESSION_RE.fullmatch(session_id): raise HTTPException(404,"非法 session_id")

    @app.get("/health")
    async def health(): return {"status":"ok","llm_mode":settings.llm_mode}
    @app.post("/api/sessions",response_model=SessionView,status_code=201)
    async def create_session(): return service.create()
    @app.get("/api/sessions",response_model=list[SessionListItem])
    async def list_sessions(limit:int=Query(50,ge=1,le=100),offset:int=Query(0,ge=0)):
        return service.list(limit,offset)
    @app.get("/api/sessions/{session_id}",response_model=SessionView)
    async def get_session(session_id:str): valid(session_id); return service.get(session_id)
    @app.get("/api/sessions/{session_id}/messages",response_model=list[MessageView])
    async def get_messages(session_id:str): valid(session_id); return service.messages(session_id)
    @app.post("/api/sessions/{session_id}/messages",response_model=MessageResponse)
    async def post_message(session_id:str,body:SubmitMessage):
        valid(session_id)
        if len(body.message)>settings.max_message_length: raise HTTPException(422,f"消息不能超过 {settings.max_message_length} 字")
        return await service.submit(session_id,body.message,body.request_id,body.expected_version)
    frontend_dist=Path(__file__).parents[2]/"apps"/"web"/"dist"
    if frontend_dist.exists():
        assets=frontend_dist/"assets"
        if assets.exists(): app.mount("/assets",StaticFiles(directory=assets),name="frontend-assets")
        @app.get("/",include_in_schema=False)
        async def index(): return FileResponse(frontend_dist/"index.html")
    else:
        @app.get("/",include_in_schema=False)
        async def index(): return {"name":settings.app_name,"message":"前端开发服务器请运行 apps/web 下的 pnpm dev"}
    return app

app=create_app()
