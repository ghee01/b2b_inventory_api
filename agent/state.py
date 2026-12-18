from typing import Annotated, TypedDict

from langchain_core.messages import AnyMessage
from langgraph.graph.message import add_messages

class AgentState(TypedDict):
    messages: Annotated[list[AnyMessage], add_messages]
    plan: str   # planner가 만든 단계 목록 (없으면 빈 문자열)
    steps: int  # agent 노드를 몇 번 실행했는지 (무한 루프 방지용)

# messages 예시
# [
#     HumanMessage(content="서보 모터 다음 달 수요 어때?"),

#     AIMessage(
#         content="",
#         tool_calls=[{"name": "search_products", "args": {"keyword": "서보 모터"}, "id": "call-1"}],
#     ),

#     ToolMessage(
#         content='{"found": 1, "products": [{"product_id": 2, "sku": "P-006", "name": "서보 모터", "stock_quantity": 500, "reorder_point": 10}]}',
#         tool_call_id="call-1",
#     ),

#     AIMessage(
#         content="",
#         tool_calls=[{"name": "get_forecast", "args": {"product_id": 2, "weeks": 4}, "id": "call-2"}],
#     ),

#     ToolMessage(
#         content='{"error": true, "status_code": 422, "message": "예측 대상이 아닙니다"}',
#         tool_call_id="call-2",
#     ),

#     AIMessage(
#         content="서보 모터는 주문이 드물어서 수요 예측 대상에서 제외돼요. 현재 재고는 500개이고 재주문 기준(10개)보다 충분해요.",
#     ),
# ]