"""
Agent 테스트. 실제 LLM과 API 서버 없이 돌아간다.

- 도구: api_client.get을 가짜로 바꿔서 응답 가공과 에러 전달을 확인
- 그래프: 정해 둔 답을 순서대로 내놓는 가짜 LLM으로 노드 연결을 확인
LLM이 도구를 '잘 고르는지'는 이 테스트로 확인할 수 없다 (실제 모델로 따로 시나리오 점검 필요).
"""
from typing import Any

import pytest
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from langchain_core.outputs import ChatGeneration, ChatResult

from agent import api_client
from agent.graph import build_graph, message_text
from agent.tools import get_forecast, get_replenishment, search_products

class ScriptedLLM(BaseChatModel):
    """준비해 둔 AIMessage를 순서대로 돌려주는 가짜 LLM."""

    script: list[Any]
    calls: int = 0

    @property
    def _llm_type(self) -> str:
        return "scripted"

    def bind_tools(self, tools, **kwargs):
        return self

    def _generate(self, messages, stop=None, run_manager=None, **kwargs):
        message = self.script[min(self.calls, len(self.script) - 1)]
        self.calls += 1
        # 진짜 LLM은 매번 새 id를 준다. 같은 객체를 재사용하면 add_messages가 같은 메시지로 보고 덮어쓴다.
        message = message.model_copy(update={"id": f"scripted-{self.calls}"})
        for call in message.tool_calls:
            call["id"] = f"call-{self.calls}"
        return ChatResult(generations=[ChatGeneration(message=message)])


def tool_call(name, args, call_id="c1"):
    return AIMessage(content="", tool_calls=[{"name": name, "args": args, "id": call_id}])


@pytest.fixture
def fake_api(monkeypatch):
    routes: dict = {}

    def fake_get(path, params=None):
        return routes[path]

    monkeypatch.setattr(api_client, "get", fake_get)
    return routes


# ---------- 도구 ----------
def test_search_products_keeps_only_needed_fields(fake_api):
    fake_api["/products"] = [
        {"id": 2, "sku": "P-006", "name": "서보 모터", "unit_price": "520000.00",
         "reorder_point": 10, "stock_quantity": 3}
    ]
    result = search_products.invoke({"keyword": "서보"})
    assert result["products"] == [
        {"product_id": 2, "sku": "P-006", "name": "서보 모터",
         "stock_quantity": 3, "reorder_point": 10}
    ]


def test_search_products_no_match(fake_api):
    fake_api["/products"] = []
    assert search_products.invoke({"keyword": "없는상품"})["found"] == 0


def test_get_forecast_summarizes_history_and_forecast(fake_api):
    fake_api["/forecasts/products/2"] = {
        "product_id": 2, "sku": "P-006", "name": "서보 모터", "model": "RandomForest",
        "backtest_wape": 0.21, "active_week_ratio": 0.9,
        "history": [{"week_start": f"2026-09-{d:02d}", "quantity": q}
                    for d, q in [(7, 10), (14, 12), (21, 8), (28, 10)]],
        "forecast": [{"week_start": "2026-10-05", "quantity": 11.04},
                     {"week_start": "2026-10-12", "quantity": 9.96}],
    }
    result = get_forecast.invoke({"product_id": 2, "weeks": 2})
    assert result["recent_4wk_avg"] == 10.0
    assert result["forecast_total"] == 21.0
    assert "history" not in result  # 12주치 원본을 LLM에 넘기지 않는다


def test_get_forecast_passes_api_error_through(fake_api):
    fake_api["/forecasts/products/9"] = {
        "error": True, "status_code": 422, "message": "예측 대상이 아닙니다"
    }
    result = get_forecast.invoke({"product_id": 9})
    assert result["error"] is True and result["status_code"] == 422


def test_get_replenishment_trims_items(fake_api):
    fake_api["/replenishment"] = {
        "as_of": "2026-11-11", "lead_time_days": 7, "cover_days": 14,
        "service_level": 0.95, "horizon_weeks": 8,
        "items": [{"product_id": 1, "sku": "P-001", "name": "산업용 센서",
                   "method": "forecast", "status": "urgent", "current_stock": 0,
                   "stockout_date": "2026-11-11", "order_by_date": "2026-11-11",
                   "recommended_qty": 40, "lead_time_demand": 12.0,
                   "safety_stock": 5.0, "reorder_level": 17.0, "note": None}],
    }
    result = get_replenishment.invoke({"needs_order_only": True})
    item = result["items"][0]
    assert item["status"] == "urgent" and item["recommended_qty"] == 40
    assert "safety_stock" not in item


# ---------- 그래프 ----------
def test_graph_calls_tool_then_answers(fake_api):
    fake_api["/replenishment"] = {
        "as_of": "2026-11-11", "lead_time_days": 7, "cover_days": 14, "items": []
    }
    llm = ScriptedLLM(script=[
        tool_call("get_replenishment", {"needs_order_only": True}),
        AIMessage(content="지금 발주할 상품은 없어요."),
    ])
    graph = build_graph(llm, use_planner=False)
    state = graph.invoke({"messages": [HumanMessage("발주할 상품 알려줘")], "plan": "", "steps": 0})

    tool_messages = [m for m in state["messages"] if isinstance(m, ToolMessage)]
    assert len(tool_messages) == 1 and '"count": 0' in tool_messages[0].content
    assert message_text(state["messages"][-1]) == "지금 발주할 상품은 없어요."


def test_graph_planner_runs_first_and_plan_is_saved(fake_api):
    llm = ScriptedLLM(script=[
        AIMessage(content="1. 도구 불필요"),
        AIMessage(content="안녕하세요!"),
    ])
    graph = build_graph(llm, use_planner=True)
    state = graph.invoke({"messages": [HumanMessage("안녕")], "plan": "", "steps": 0})
    assert state["plan"] == "1. 도구 불필요"
    assert message_text(state["messages"][-1]) == "안녕하세요!"
    assert llm.calls == 2


def test_graph_stops_when_tool_loop_exceeds_limit(fake_api):
    fake_api["/inventory"] = []
    llm = ScriptedLLM(script=[tool_call("get_inventory", {})])  # 계속 도구만 부른다
    graph = build_graph(llm, use_planner=False, max_steps=2)
    state = graph.invoke({"messages": [HumanMessage("재고?")], "plan": "", "steps": 0})
    assert "한도" in message_text(state["messages"][-1])
    assert llm.calls == 2