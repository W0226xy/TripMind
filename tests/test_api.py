from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4
from conftest import send

def test_incomplete_then_multiturn_ready(client,session_id):
    r=send(client,session_id,"想去杭州玩3天").json()
    assert r["status"]=="collecting" and "start_date" in r["missing_fields"]
    r=send(client,session_id,"2027年1月2日，2个成人1个小孩，预算总共3000，高铁",str(uuid4()),r["requirements_version"]).json()
    assert r["status"]=="ready" and r["requirements"]["travelers"]["total"]==3
    sessions=client.get("/api/sessions").json()
    assert sessions[0]["session_id"]==session_id and sessions[0]["title"]=="杭州三日游"

def test_idempotent_request(client,session_id):
    rid=str(uuid4()); first=send(client,session_id,"去成都玩2天",rid).json(); second=send(client,session_id,"去成都玩2天",rid).json()
    assert first==second
    assert len(client.get(f"/api/sessions/{session_id}/messages").json())==2

def test_restart_persistence(tmp_path):
    from fastapi.testclient import TestClient
    from tripmind.config import Settings
    from tripmind.main import create_app
    cfg=Settings(database_url=f"sqlite:///{tmp_path/'persist.db'}",llm_mode="mock")
    with TestClient(create_app(cfg)) as c:
        sid=c.post('/api/sessions').json()['session_id']; send(c,sid,"去成都玩2天",str(uuid4()))
    with TestClient(create_app(cfg)) as c:
        assert c.get(f'/api/sessions/{sid}').json()['requirements']['destination']=='成都'
        assert len(c.get(f'/api/sessions/{sid}/messages').json())==2

def test_existing_sqlite_session_schema_is_migrated(tmp_path):
    from sqlalchemy import create_engine, text
    from fastapi.testclient import TestClient
    from tripmind.config import Settings
    from tripmind.domain import TravelRequirements
    from tripmind.main import create_app
    path=tmp_path/'legacy.db'; engine=create_engine(f"sqlite:///{path}")
    with engine.begin() as connection:
        connection.execute(text("CREATE TABLE sessions (id VARCHAR(64) PRIMARY KEY, created_at DATETIME, updated_at DATETIME, requirements_json TEXT, pending_json TEXT, requirements_version INTEGER)"))
        connection.execute(text("INSERT INTO sessions VALUES (:id, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP, :requirements, '[]', 0)"),{"id":"a"*32,"requirements":TravelRequirements(destination="苏州").model_dump_json()})
    with TestClient(create_app(Settings(database_url=f"sqlite:///{path}",llm_mode="mock"))) as c:
        restored=c.get(f"/api/sessions/{'a'*32}").json()
        assert restored["requirements"]["destination"]=="苏州"
        assert restored["reference_plan"] is None and restored["response_strategy"]=="general"

def test_version_conflict_prevents_silent_overwrite(client,session_id):
    v=client.get(f"/api/sessions/{session_id}").json()["requirements_version"]
    assert send(client,session_id,"预算总共3000",str(uuid4()),v).status_code==200
    conflict=send(client,session_id,"预算总共5000",str(uuid4()),v)
    assert conflict.status_code==409
    assert client.get(f"/api/sessions/{session_id}").json()["requirements"]["budget"]["amount"]==3000

def test_concurrent_same_version_has_one_winner(client,session_id):
    v=client.get(f"/api/sessions/{session_id}").json()["requirements_version"]
    def submit(amount): return send(client,session_id,f"预算总共{amount}",str(uuid4()),v).status_code
    with ThreadPoolExecutor(max_workers=2) as pool:
        statuses=list(pool.map(submit,[3000,5000]))
    assert sorted(statuses)==[200,409]

def test_validation_and_invalid_session(client,session_id):
    assert client.post(f"/api/sessions/{session_id}/messages",json={"message":" ","request_id":str(uuid4())}).status_code==422
    assert client.get('/api/sessions/not-valid').status_code==404

def test_model_failure_does_not_save(tmp_path):
    from datetime import date
    from fastapi.testclient import TestClient
    from tripmind.config import Settings
    from tripmind.llm import ModelError
    from tripmind.main import create_app
    app=create_app(Settings(database_url=f"sqlite:///{tmp_path/'fail.db'}",llm_mode="mock"))
    async def fail(_): raise ModelError("模型调用失败")
    app.state.service.graph.ainvoke=fail
    with TestClient(app) as c:
        sid=c.post('/api/sessions').json()['session_id']; response=send(c,sid,"去成都",str(uuid4()))
        assert response.status_code==502 and c.get(f'/api/sessions/{sid}/messages').json()==[]

def test_ambiguous_date_pending(client,session_id):
    r=send(client,session_id,"下周末去杭州玩2天",str(uuid4())).json()
    assert r['pending_confirmations'][0]['field']=='start_date'
    assert r['requirements']['start_date'] is None
    restored=client.get(f"/api/sessions/{session_id}").json()
    assert restored['pending_confirmations']
    confirmed=send(client,session_id,"确认",str(uuid4()),r['requirements_version']).json()
    assert confirmed['requirements']['start_date']==r['pending_confirmations'][0]['proposed_value']
    assert confirmed['pending_confirmations']==[]

def test_reference_plan_answers_before_collecting_full_form(client,session_id):
    result=send(client,session_id,"给我安排一下3天的苏州旅行",str(uuid4())).json()
    assert result["response_strategy"]=="reference_plan"
    assert result["answerable"] is True
    assert result["required_clarifications"]==[]
    assert result["requirements"]["destination"]=="苏州" and result["requirements"]["days"]==3
    assert result["requirements"]["start_date"] is None and result["requirements"]["budget"] is None
    assert result["reference_plan"]["validation_status"]=="reference_only"
    assert len(result["reference_plan"]["daily"])==3
    assert not any(label in result["assistant_message"] for label in ("预算待补充","人数待补充","出发：待补充"))

def test_exploration_does_not_invent_date_or_force_form(client,session_id):
    result=send(client,session_id,"最近有什么适合旅游的地方？只是先看看。",str(uuid4())).json()
    assert result["response_strategy"]=="exploration" and result["answerable"] is True
    assert result["required_clarifications"]==[]
    assert result["requirements"]["start_date"] is None
    assert result["requirements"]["start_date_state"]=="unknown"

def test_consultation_for_seniors_answers_with_source_caution(client,session_id):
    result=send(client,session_id,"苏州有哪些适合带老人去的地方？",str(uuid4())).json()
    assert result["response_strategy"]=="consultation"
    assert result["required_clarifications"]==[]
    assert "无法实时核实" in result["assistant_message"]
    assert result["requirements"]["destination"]=="苏州"

def test_unspecified_date_stops_date_question_and_keeps_reference_plan(client,session_id):
    first=send(client,session_id,"给我安排苏州3天旅行",str(uuid4())).json()
    second=send(client,session_id,"还没决定哪天出发，先给个方案",str(uuid4()),first["requirements_version"]).json()
    assert second["requirements"]["start_date_state"]=="unspecified"
    assert second["reference_plan"] is not None
    assert not any(item["field"]=="start_date" for item in second["required_clarifications"])

def test_plan_without_destination_only_requires_destination(client,session_id):
    result=send(client,session_id,"帮我安排3天旅行",str(uuid4())).json()
    assert result["response_strategy"]=="reference_plan" and result["answerable"] is False
    assert [item["field"] for item in result["required_clarifications"]]==["destination"]
    assert result["optional_fields"]==[]

def test_reference_plan_can_be_adjusted_without_recollecting(client,session_id):
    first=send(client,session_id,"给我安排苏州3天旅行",str(uuid4())).json()
    plan_id=first["reference_plan"]["plan_id"]
    second=send(client,session_id,"第二天换成室内活动",str(uuid4()),first["requirements_version"]).json()
    assert second["response_strategy"]=="modification"
    assert second["reference_plan"]["plan_id"]==plan_id
    assert "室内" in second["reference_plan"]["daily"][1]["title"]
    assert second["requirements"]["days"]==3
    assert second["required_clarifications"]==[]

def test_realtime_ticket_request_never_invents_availability(client,session_id):
    result=send(client,session_id,"查一下明天这个景点还有没有票",str(uuid4())).json()
    assert result["response_strategy"]=="tool_limited"
    assert result["requirements"]["start_date"] is None
    assert "不能核实" in result["assistant_message"]
    assert "确认有票" not in result["assistant_message"] and "已经售罄" not in result["assistant_message"]

def test_exploration_can_switch_to_concrete_plan(client,session_id):
    first=send(client,session_id,"最近有什么适合旅游的地方？只是先看看。",str(uuid4())).json()
    second=send(client,session_id,"决定去苏州，2027年5月2日出发",str(uuid4()),first["requirements_version"]).json()
    assert second["response_strategy"]=="concrete_plan"
    assert second["requirements"]["destination"]=="苏州"
    assert second["requirements"]["start_date"]=="2027-05-02"
    assert second["reference_plan"]["validation_status"]=="reference_only"

def test_model_failure_preserves_existing_reference_plan(client,session_id):
    from tripmind.llm import ModelError
    first=send(client,session_id,"给我安排苏州3天旅行",str(uuid4())).json()
    plan_id=first["reference_plan"]["plan_id"]
    async def fail(_): raise ModelError("模型调用失败")
    client.app.state.service.graph.ainvoke=fail
    failed=send(client,session_id,"第二天换成室内活动",str(uuid4()),first["requirements_version"])
    assert failed.status_code==502
    restored=client.get(f"/api/sessions/{session_id}").json()
    assert restored["reference_plan"]["plan_id"]==plan_id
