"""
터미널에서 Agent에게 질문하기

  python -m agent.cli            # 대화형
  python -m agent.cli -v         # 어떤 도구를 어떤 순서로 불렀는지도 출력
  python -m agent.cli -q "지금 발주해야 할 상품 알려줘"
"""
import argparse
import json

from langchain_core.messages import AIMessage, HumanMessage, ToolMessage

from agent import config
from agent.graph import build_graph, message_text

def make_llm():
    from langchain_google_genai import ChatGoogleGenerativeAI

    return ChatGoogleGenerativeAI(model=config.GEMINI_MODEL, temperature=0, max_retries=0, timeout=60)

def ask(graph, history: list, question: str, verbose: bool = False) -> list:
    """질문 하나를 처리하고 갱신된 대화 기록을 돌려준다."""
    messages = [*history, HumanMessage(question)]
    final_state = None
    printed = len(messages) # 이미 알고 있는 메시지는 건너뛰고 새로 생긴 것만 출력
    for chunk in graph.stream(
        {'messages':messages, 'plan':'', 'steps':0}, stream_mode='values'
    ):
        # 노드가 하나 실행될 때마다 갱신된 상태가 한 번씩 들어옴
        final_state = chunk
        if verbose:
            for message in chunk['messages'][printed:]:
                if isinstance(message, AIMessage) and message.tool_calls:
                    for call in message.tool_calls:
                        args = json.dumps(call['args'], ensure_ascii=False)
                        print(f'  [도구 호출] {call["name"]}({args})')
                elif isinstance(message, ToolMessage):
                    print(f'  [도구 결과] {str(message.content)[:200]}')
        printed = len(chunk['messages'])
    if verbose and final_state and final_state.get('plan'):
        print(f'  [계획]\n{final_state["plan"]}')
    return final_state['messages']

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('-q', '--question')
    parser.add_argument('-v', '--verbose', action='store_true')
    args = parser.parse_args()

    graph = build_graph(make_llm())
    history: list = []
    if args.question:
        history = ask(graph, history, args.question, args.verbose)
        print(message_text(history[-1]))
        return

    print('STOCKFLOW Agent (종료: 빈 줄 또는 Ctrl+C)')
    while True:
        question = input('\n질문> ').strip()
        if not question:
            break
        history = ask(graph, history, question, args.verbose)
        print('\n' + message_text(history[-1]))

if __name__ == '__main__':
    main()