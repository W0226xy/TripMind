from datetime import date
import pytest
from tripmind.domain import ExtractionResult, TravelRequirements
from tripmind.llm import MockExtractor
from tripmind.requirements import MergeError, merge_requirements, missing_fields

def patch(*operations): return ExtractionResult(operations=list(operations))
def setop(field,value): return {"op":"set","field":field,"value":value}

def test_complete_requirement_is_ready():
    r=merge_requirements(TravelRequirements(),patch(setop("destination","杭州"),setop("start_date","2027-01-01"),setop("days",3),setop("travelers",{"adults":2,"children":1,"seniors":0}),setop("budget",{"amount":3000,"scope":"total"}),setop("transport","高铁")))
    assert r.status=="ready" and missing_fields(r)==[]

def test_budget_only_update_preserves_other_fields():
    original=merge_requirements(TravelRequirements(),patch(setop("destination","杭州"),setop("days",3),setop("budget",{"amount":2000,"scope":"total"})))
    updated=merge_requirements(original,patch(setop("budget",{"amount":3000,"scope":"total"})))
    assert updated.destination=="杭州" and updated.days==3 and updated.budget.amount==3000

def test_increment_lists_and_clear():
    r=merge_requirements(TravelRequirements(),patch(setop("travelers",{"adults":2,"children":1,"seniors":0}),{"op":"list_add","field":"constraints","values":["不爬山"]}))
    r=merge_requirements(r,patch({"op":"increment","field":"travelers.children","amount":1},{"op":"list_remove","field":"constraints","values":["不爬山"]},{"op":"clear","field":"start_date","disposition":"unspecified"}))
    assert r.travelers.children==2 and r.travelers.total==4 and r.constraints==[] and r.start_date_state=="unspecified"

@pytest.mark.parametrize("operation",[setop("days",6),setop("budget",{"amount":0,"scope":"total"}),setop("travelers",{"adults":0,"children":0,"seniors":0})])
def test_invalid_patch_is_atomic(operation):
    old=TravelRequirements(destination="成都")
    with pytest.raises(MergeError): merge_requirements(old,patch(operation))
    assert old.destination=="成都" and old.days is None

@pytest.mark.asyncio
async def test_relative_and_ambiguous_dates():
    ex=MockExtractor(); current=TravelRequirements()
    tomorrow=await ex.extract("明天出发",current,date(2026,11,26))
    assert tomorrow.operations[0].value=="2026-11-27"
    weekend=await ex.extract("下周末出发",current,date(2026,11,26))
    assert weekend.pending_confirmations and not weekend.operations

@pytest.mark.asyncio
async def test_family_total_does_not_guess_composition():
    result=await MockExtractor().extract("我们一家三口去杭州",TravelRequirements(),date(2026,11,26))
    merged=merge_requirements(TravelRequirements(),result)
    assert merged.travelers.total==3 and not merged.travelers.composition_confirmed and "travelers" in missing_fields(merged)

@pytest.mark.asyncio
async def test_route_and_optional_preferences():
    result=await MockExtractor().extract("从上海去杭州玩3天，喜欢美食，必去西湖",TravelRequirements(),date(2026,11,26))
    merged=merge_requirements(TravelRequirements(),result)
    assert (merged.origin,merged.destination,merged.days)==("上海","杭州",3)
    assert merged.preferences==["美食"] and merged.must_visit==["西湖"]

@pytest.mark.asyncio
async def test_chinese_number_of_days_matches_ui_examples():
    result=await MockExtractor().extract("想去苏州玩两天",TravelRequirements(),date(2026,11,26))
    merged=merge_requirements(TravelRequirements(),result)
    assert merged.destination=="苏州" and merged.days==2
