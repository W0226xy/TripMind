import asyncio
from datetime import datetime, timedelta
from uuid import uuid4
from zoneinfo import ZoneInfo

import httpx
import pytest
from fastapi.testclient import TestClient

from tripmind.config import Settings
from tripmind.main import create_app
from tripmind.tools import ToolService, ToolQuery, safe_url
from tripmind.db import Database
from tripmind.graph import build_graph
from tripmind.llm import MockExtractor
from tripmind.service import SessionService, ConflictError


def settings(**kw):
    return Settings(_env_file=None, tools_mode='mock', **kw)


@pytest.mark.asyncio
async def test_cache_parameters_and_expiration():
    tools=ToolService(settings(place_ttl_seconds=.01))
    q=ToolQuery(kind='places',city='苏州',query='园林')
    assert not (await tools.execute(q)).cached
    assert (await tools.execute(q)).cached
    assert not (await tools.execute(q.model_copy(update={'city':'杭州'}))).cached
    await asyncio.sleep(.02)
    assert not (await tools.execute(q)).cached








@pytest.mark.asyncio
async def test_weather_range_and_date():
    t=ToolService(settings())
    today=datetime.now(ZoneInfo('Asia/Shanghai')).date()
    assert (await t.execute(ToolQuery(kind='weather',city='苏州',date=today.isoformat()))).status=='success'
    assert (await t.execute(ToolQuery(kind='weather',city='苏州',date=(today+timedelta(days=9)).isoformat()))).status=='empty'
    assert (await t.execute(ToolQuery(kind='weather',city='苏州'))).status=='invalid'


def test_urls():
    for url in ['javascript:alert(1)','http://127.0.0.1/a','http://localhost','http://169.254.169.254','https://a.local']:
        assert safe_url(url) is None
    assert safe_url('https://www.szmuseum.com/')


def test_complete_query_chain_and_restore(tmp_path):
    cfg=settings(llm_mode='mock',database_url=f"sqlite:///{tmp_path/'tools.db'}")
    with TestClient(create_app(cfg)) as c:
        sid=c.post('/api/sessions').json()['session_id']
        def send(text,rid=None): return c.post(f'/api/sessions/{sid}/messages',json={'message':text,'request_id':rid or str(uuid4())}).json()
        result=send('苏州有哪些值得去的园林？')
        assert result['tool_results'][0]['demo'] and result['requirements']['must_visit']==[]
        assert result['required_clarifications']==[]
        send('拙政园')
        rid=str(uuid4())
        result=send('从那里去苏州站',rid)
        route=result['tool_results'][0]
        assert route['tool']=='route' and route['data'][0]['duration_s']==1200
        assert route['data'][0]['origin']=='拙政园'
        assert result['requirements']['origin'] is None
        assert send('从那里去苏州站',rid)==result
        before=len(c.get(f'/api/sessions/{sid}/messages').json())
        assert send('预算改成3000，其他不变')['tool_results']==[]
    with TestClient(create_app(cfg)) as c:
        messages=c.get(f'/api/sessions/{sid}/messages').json()
        assert len(messages)==before+2
        assert any(m['tool_results'] for m in messages)




@pytest.mark.asyncio
async def test_two_service_instances_detect_conflict_and_duplicate(tmp_path):
    database=Database(f"sqlite:///{tmp_path/'race.db'}"); database.create_all()
    arrived=0
    barrier=asyncio.Event()
    graph=build_graph(MockExtractor(),'Asia/Shanghai')
    class SlowGraph:
        async def ainvoke(self,state):
            nonlocal arrived
            arrived+=1
            if arrived==2: barrier.set()
            await barrier.wait()
            return await graph.ainvoke(state)
    a=SessionService(database,SlowGraph()); b=SessionService(database,SlowGraph())
    sid=a.create().session_id
    results=await asyncio.gather(a.submit(sid,'预算改成3000',str(uuid4())),b.submit(sid,'预算改成4000',str(uuid4())),return_exceptions=True)
    assert sum(isinstance(r,ConflictError) for r in results)==1
    assert len(a.messages(sid))==2


def test_pending_survives_unrelated_query_and_cancels(tmp_path):
    with TestClient(create_app(settings(llm_mode='mock',database_url=f"sqlite:///{tmp_path/'pending.db'}"))) as c:
        sid=c.post('/api/sessions').json()['session_id']
        def send(text): return c.post(f'/api/sessions/{sid}/messages',json={'message':text,'request_id':str(uuid4())}).json()
        pending=send('下周末去苏州')['pending_confirmations']
        assert pending
        assert send('苏州有哪些园林')['pending_confirmations']==pending
        assert send('取消待确认')['pending_confirmations']==[]




def test_route_ambiguity_and_choice(tmp_path):
    with TestClient(create_app(settings(llm_mode='mock',database_url=f"sqlite:///{tmp_path/'choice.db'}"))) as c:
        sid=c.post('/api/sessions').json()['session_id']
        def send(text): return c.post(f'/api/sessions/{sid}/messages',json={'message':text,'request_id':str(uuid4())}).json()
        r=send('苏州园林到苏州站怎么走')
        assert r['tool_results'][0]['status']=='ambiguous'
        r=send('拙政园')
        assert r['tool_results'][0]['tool']=='route'


@pytest.mark.asyncio
async def test_partial_success_and_no_requirement_form():
    from tripmind.domain import ExtractionResult, TravelRequirements
    from tripmind.tools import ToolResult
    class Decision:
        async def extract(self,*args):
            return ExtractionResult(tool_queries=[ToolQuery(kind='places',city='苏州',query='拙政园'),ToolQuery(kind='weather',city='苏州',date='2026-11-26')])
    class Partial(ToolService):
        async def execute(self,q,request_id=''):
            if q.kind=='weather': return ToolResult(tool='weather',status='timeout',notes=['天气查询超时'])
            return self.demo(q)
    graph=build_graph(Decision(),'Asia/Shanghai',Partial(settings()))
    result=await graph.ainvoke({'session_id':'test','user_message':'园林和天气','requirements':TravelRequirements()})
    assert [r.status for r in result['tool_results']]==['success','timeout']
    assert result['required_clarifications']==[]


@pytest.mark.asyncio
async def test_confirm_pending_date_resolves_only_one():
    from tripmind.domain import TravelRequirements, PendingConfirmation
    graph=build_graph(MockExtractor(),'Asia/Shanghai')
    result=await graph.ainvoke({'session_id':'test','user_message':'确认','requirements':TravelRequirements(),'pending_confirmations':[PendingConfirmation(field='start_date',proposed_value='2026-12-01',reason='日期有歧义')]})
    assert result['pending_confirmations']==[]
    assert result['merged'].start_date.isoformat()=='2026-12-01'
