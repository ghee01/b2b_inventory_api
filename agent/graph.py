"""
LangGraph 구성

START → planner → agent ↔ tools → END
                      \\→ limit → END   (도구 호출 횟수 초과)

- planner: 질문을 단계로 분해한다 (USE_PLANNER=false면 건너뜀)
- agent  : 도구를 고르거나 최종 답변을 쓴다. 최종 답변도 이 노드가 쓴다.
           (답변 전용 노드를 따로 두면 LLM 호출이 1번 늘어서 무료 등급에 부담이라 합쳤다)
- tools  : 도구 실행
- limit  : MAX_AGENT_STEPS를 넘으면 안내 문구를 남기고 종료
"""
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage
from langgraph.graph import END, START, StateGraph
from langgraph.prebuilt import ToolNode

from agent import config
from agent.prompts import AGENT_PROMPT, PLANNER_PROMPT
from agent.state import AgentState
from agent.tools import TOOLS

def message_text(message) -> str:
    """Gemini는 content를 문자열 또는 조각 리스트로 줄 수 있어서 둘 다 처리한다."""
    content = message.content
    if isinstance(content, str):
        return content
    return "".join(
        part.get('text', '') if isinstance(part, dict) else str(part) for part in content
    )

def build_graph(llm, use_planner: bool | None=None, max_steps: int | None=None):
    use_planner = config.USE_PLANNER if use_planner is None else use_planner
    max_steps = config.MAX_AGENT_STEPS if max_steps is None else max_steps
    llm_with_tools = llm.bind_tools(TOOLS)

    def planner(state: AgentState):
        if not use_planner:
            return {'plan':'', 'steps':0}
        question = next(
            (m for m in reversed(state['messages']) if isinstance(m, HumanMessage))
        )
        if question is None:
            return {'plan':'', 'steps':0}
        reply = llm.invoke([SystemMessage(PLANNER_PROMPT), question])
        return {'plan':message_text(reply).strip(), 'steps':0}

    def agent(state: AgentState):
        system = AGENT_PROMPT
        if state.get('plan'):
            system += f'\n이번 질문에 대한 작업 계획(참고용, 결과에 따라 바꿔도 된다):\n{state["plan"]}'
        reply = llm_with_tools.invoke([SystemMessage(system), *state['messages']])
        return {'messages':[reply], 'steps':state.get('steps', 0) + 1}

    def route_after_agent(state: AgentState):
        last = state['messages'][-1]
        if not getattr(last, 'tool_calls', None):   # 'tool_calls'가 없을 때
            return END
        if state['steps'] >= max_steps:
            return 'limit'
        return 'tools'

    def limit(_: AgentState):
        return {
            'messages':[
                AIMessage(
                    content='도구 호출 횟수 한도에 도달해서 여기서 멈췄어요. '
                    '질문을 더 구체적으로(상품 하나씩) 나눠서 다시 물어봐 주세요.'
                )
            ]
        }

    graph = StateGraph(AgentState)
    graph.add_node('planner', planner)
    graph.add_node('agent', agent)
    graph.add_node('tools', ToolNode(TOOLS))
    graph.add_node('limit', limit)

    graph.add_edge(START, 'planner')
    graph.add_edge('planner', 'agent')
    graph.add_conditional_edges(
        'agent', route_after_agent, {'tools':'tools', 'limit':'limit', END:END}
    )
    graph.add_edge('tools', 'agent')
    graph.add_edge('limit', END)
    return graph.compile()