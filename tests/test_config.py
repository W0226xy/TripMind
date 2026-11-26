from tripmind.config import Settings
from tripmind.llm import extraction_system_prompt
from datetime import date


def test_openai_schema_uses_compatible_mode_by_default():
    assert Settings().openai_strict_schema is False


def test_model_timeout_leaves_room_for_structured_generation():
    assert Settings(_env_file=None).llm_timeout_seconds == 90


def test_real_model_prompt_extracts_facts_from_itinerary_requests():
    prompt=extraction_system_prompt(date(2026,11,26))
    assert "3天的苏州旅行" in prompt
    assert "destination=苏州、days=3" in prompt
    assert "优先回答用户当前问题" in prompt
    assert "tool_limited" in prompt
    assert "不要机械复述完整需求摘要" in prompt
