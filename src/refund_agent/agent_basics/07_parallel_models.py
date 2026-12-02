"""Agent 기초 07: 두 모델에게 동시에 묻기 — 같은 질문을 OpenAI와 Claude에 병렬로 보내고, 두 답을 하나로 종합한다.

06번과 달라진 점
  05·06번은 Agent였다. 어떤 Tool을 몇 번 부를지, 언제 끝낼지를 모델이 정했다.
  이 파일은 워크플로우다. 흐름을 코드가 정한다. 언제나 두 모델에게 묻고, 언제나 그 다음에 종합한다. Tool은 쓰지 않는다.
  이 흐름은 "모델 → Tool → 모델" 반복이 아니라서 create_agent로 만들 수 없다. StateGraph로 직접 짠다.

init_chat_model과 노드 공장
  두 질문 노드가 하는 일은 같고 모델만 다르다. init_chat_model은 모델을 문자열로 받는다(01번).
  그래서 노드 함수를 한 번만 쓰고, 문자열만 바꿔 두 번 만든다. make_ask(model_id)가 그 일을 한다.
  안쪽 함수 ask는 바깥의 model을 기억한다(closure). 만들어진 두 ask는 서로 다른 model을 갖는다.

병렬 실행 (LangGraph 기초 7·8번)
  START에서 두 질문 노드로 갈라지면 둘은 같은 단계에서 동시에 실행된다.
    걸리는 시간은 두 응답 시간의 합이 아니라 느린 쪽 하나다. 아래 출력의 시각으로 확인한다.
  두 노드가 같은 키 answers에 쓰므로 reducer가 필요하다. operator.add로 두 리스트를 이어 붙인다.
    같은 단계 안에서 어느 답이 먼저 붙을지는 보장되지 않는다. 그래서 답마다 어느 모델의 것인지(model)를 함께 적는다.
  summarize는 add_edge([질문 노드들], "summarize")로, 질문 노드가 모두 끝난 뒤 한 번 실행한다.

한쪽이 실패할 때
  노드에서 예외가 올라오면 그래프 전체가 멈춘다. 성공한 쪽의 답도 받지 못한다.
  그래서 ask가 예외를 잡아 error에 적어 반환한다. summarize는 성공한 답만 쓰고, 하나도 없으면 모델을 부르지 않는다.
  제조사를 둘 쓰면 장애 지점도 둘이 된다. 키 만료, 모델 이름 오타, 한도 초과가 한쪽에서만 나는 일은 흔하다.

이것은 검색이 아니다
  두 모델은 학습한 지식으로 답한다. 웹을 찾아보지 않는다. 최신 정보가 필요하면 각 제조사의 웹 검색 Tool을 붙여야 한다.

왜 쓰는가
  모델마다 아는 것과 틀리는 곳이 다르다. 두 답이 일치하는 내용은 더 믿을 만하고, 갈리는 내용은 확인이 필요한 곳이다.
  종합을 맡은 모델은 자기 제조사의 답을 더 믿을 수 있다. 그래서 종합 지시에 "어느 모델의 말인지 밝혀라"를 넣는다.

실행: uv run python src/refund_agent/agent_basics/07_parallel_models.py
"""
import operator
import time
from typing import Annotated, Protocol, TypedDict

from dotenv import load_dotenv
from langchain.chat_models import init_chat_model
from langchain.messages import AIMessage, HumanMessage, SystemMessage
from langchain_core.language_models import BaseChatModel
from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph

load_dotenv()

OPENAI_MODEL = "openai:gpt-6.2-sol"
CLAUDE_MODEL = "anthropic:claude-haiku-5-5"

# [그래프]
#   START ─┬→ ask_openai ─┬→ summarize → END
#          └→ ask_claude ─┘
#   두 질문 노드는 같은 단계에서 동시에 실행된다. summarize는 둘이 모두 끝난 뒤 한 번 실행된다.


# 1. State
class Answer(TypedDict):
    model: str      # 어느 모델의 답인가
    text: str       # 답. 실패하면 빈 문자열
    error: str      # 예외의 종류. 성공하면 빈 문자열
    seconds: float  # 응답에 걸린 시간


class State(TypedDict):
    keyword: str                                    # 입력
    answers: Annotated[list[Answer], operator.add]  # 두 질문 노드가 같은 단계에서 쓴다 → reducer로 이어 붙인다
    summary: str                                    # summarize가 쓴다


class StateUpdate(TypedDict, total=False):
    answers: list[Answer]
    summary: str


class AskNode(Protocol):
    """make_ask가 돌려주는 노드 함수의 모양. state를 받아 갱신을 반환한다."""

    def __call__(self, state: State) -> StateUpdate: ...


# 2. Node 공장: 모델 문자열을 받아 질문 노드를 만든다. 노드 함수는 하나고, 문자열만 다르다.
def make_ask(model_id: str) -> AskNode:
    model: BaseChatModel = init_chat_model(model_id, max_tokens=1000)

    def ask(state: State) -> StateUpdate:
        started = time.perf_counter()
        text, error = "", ""
        try:
            reply: AIMessage = model.invoke(f"'{state['keyword']}'를 세 문장으로 설명해줘.")
            text = reply.text
        except Exception as exc:  # 한쪽의 실패가 그래프 전체를 멈추지 않게 여기서 잡는다
            error = type(exc).__name__  # 오류 글에는 API 키 일부가 섞일 수 있다. 종류만 적는다
        answer: Answer = {"model": model_id, "text": text, "error": error, "seconds": time.perf_counter() - started}
        return {"answers": [answer]}  # 이번에 생긴 답 하나만 반환한다. 붙이는 일은 reducer가 한다

    return ask


# 종합 노드: 성공한 답만 모아 한 모델에게 정리시킨다. 보내는 메시지는 지시(system)와 자료(human) 둘이다(02번).
summarizer: BaseChatModel = init_chat_model(CLAUDE_MODEL, max_tokens=1000)
SUMMARY_RULE = (
    "너는 여러 모델의 답을 종합하는 편집자다. 답들이 일치하는 내용과 서로 다른 내용을 나누어 정리하라. "
    "서로 다른 내용은 어느 모델의 말인지 밝혀라. 답이 하나뿐이면 하나뿐이었다고 밝히고 그 답을 요약하라. "
    "다섯 줄을 넘기지 마라."
)


def summarize(state: State) -> StateUpdate:
    good = [a for a in state["answers"] if not a["error"]]
    if not good:
        return {"summary": "답을 준 모델이 없어 종합하지 못했다."}
    material = "\n\n".join(f"[{a['model']}의 답]\n{a['text']}" for a in good)
    reply: AIMessage = summarizer.invoke(
        [SystemMessage(SUMMARY_RULE), HumanMessage(f"키워드: {state['keyword']}\n\n{material}")]
    )
    return {"summary": reply.text}


# 3. Graph: 질문 노드를 dict로 받아 만든다. 모델을 바꾸거나 늘리려면 dict만 고친다.
def build(models: dict[str, str]) -> CompiledStateGraph[State]:
    builder: StateGraph[State] = StateGraph(State)
    for name, model_id in models.items():
        builder.add_node(name, make_ask(model_id))
        builder.add_edge(START, name)                # START에서 여러 노드로 → 같은 단계에서 동시에 실행
    builder.add_node("summarize", summarize)
    builder.add_edge(list(models), "summarize")      # 출발 노드가 리스트 → 모두 끝난 뒤 한 번 실행
    builder.add_edge("summarize", END)
    return builder.compile()


def run(graph: CompiledStateGraph[State], keyword: str) -> None:
    """실행하면서 노드가 끝난 시각을 찍고, 끝나면 답과 종합을 보여 준다."""
    started = time.perf_counter()
    answers: list[Answer] = []
    summary = ""
    initial: State = {"keyword": keyword, "answers": [], "summary": ""}
    for chunk in graph.stream(initial, stream_mode="updates"):  # 노드가 끝날 때마다 그 노드의 갱신이 온다(13번)
        for node, update in chunk.items():
            print(f"  {time.perf_counter() - started:4.1f}초에 [{node}] 끝")
            answers += update.get("answers", [])
            summary = update.get("summary", summary)
    for a in answers:
        shown = f"오류 {a['error']}" if a["error"] else repr(a["text"][:50])
        print(f"  {a['model']:<28} {a['seconds']:4.1f}초  {shown}")
    print("  응답 시간의 합:", f"{sum(a['seconds'] for a in answers):.1f}초")
    print("[종합]\n" + summary)


KEYWORD = "RAG"

# 4. 실행 1: 두 모델에게 동시에 묻는다.
print(f"[1. 두 모델에게 동시에] 키워드: {KEYWORD}")
run(build({"ask_openai": OPENAI_MODEL, "ask_claude": CLAUDE_MODEL}), KEYWORD)

# 5. 실행 2: 한쪽이 실패하는 경우. 없는 모델 이름을 넣어 OpenAI 쪽을 일부러 실패시킨다.
print("\n[2. 한쪽이 실패] OpenAI 쪽에 없는 모델 이름을 넣었다.")
run(build({"ask_openai": "openai:no-such-model", "ask_claude": CLAUDE_MODEL}), KEYWORD)
# [1. 두 모델에게 동시에] 키워드: RAG
#    1.7초에 [ask_claude] 끝
#    3.6초에 [ask_openai] 끝                             ← 3.6초 걸린 OpenAI가 시작 3.6초 뒤에 끝났다. 둘이 동시에 출발했다는 뜻이다
#    5.9초에 [summarize] 끝                              ← 둘이 모두 끝난 뒤에 시작했다
#   anthropic:claude-haiku-5-5    1.7초  'RAG(Retrieval-Augmented Generation, 검색 증강 생성)는 언어 '
#   openai:gpt-6.2-sol            3.6초  'RAG(검색 증강 생성)는 AI가 답변을 만들기 전에 외부 문서나 데이터베이스에서 질문과 '
#   응답 시간의 합: 5.3초                                 ← 차례로 불렀다면 질문에만 5.3초다. 병렬이라 느린 쪽인 3.6초만 걸렸다
# [종합]
# **일치하는 내용:** RAG는 답변을 생성하기 전에 외부 문서나 데이터베이스에서 관련 정보를 검색해 질문과 함께 모델에 제공하는 기법이며, ...
# **서로 다른 내용:**
# - Anthropic(claude-haiku-5-5): 환각(hallucination)을 줄이고 답변의 근거를 제시할 수 있다는 장점을 강조한다.
# - OpenAI(gpt-6.2-sol): 검색 결과가 부정확하거나 관련성이 낮으면 답변 품질이 떨어질 수 있다는 한계를 언급한다.
#
# [2. 한쪽이 실패] OpenAI 쪽에 없는 모델 이름을 넣었다.
#    0.5초에 [ask_openai] 끝                             ← 실패는 빨리 돌아온다. 그래도 노드는 정상적으로 "끝"났다. 예외를 잡았기 때문이다
#    1.5초에 [ask_claude] 끝
#    3.3초에 [summarize] 끝
#   openai:no-such-model          0.5초  오류 OpenAIModelNotFoundError
#   anthropic:claude-haiku-5-5    1.5초  'RAG(Retrieval-Augmented Generation)는 질문과 관련된 문서를 외'
#   응답 시간의 합: 2.0초
# [종합]
# [anthropic:claude-haiku-5-5]의 답변 하나만 있어 비교할 내용은 없습니다.
# RAG(검색 증강 생성)는 질문과 관련된 문서를 외부 저장소에서 먼저 검색한 뒤, ...
#   ← 시간과 문장은 실행할 때마다 다르다. 어느 모델이 먼저 끝나는지도 바뀔 수 있다

# build의 dict에 "ask_sonnet": "anthropic:claude-sonnet-5-5"를 한 줄 더해 보라. 질문 노드가 셋이 되고 셋이 동시에 출발한다.
#   make_ask도 build도 고칠 필요가 없다. 노드 함수를 문자열로 찍어 내도록 만든 덕이다.
# ask의 try/except를 지우고 model.invoke만 남겨 2번을 실행해 보라. OpenAIModelNotFoundError가 그대로 올라와 프로그램이 멈춘다.
#   Claude는 정상으로 답했지만 그 답도 받지 못한다.
# State의 answers를 reducer 없이 list[Answer]로 선언해 보라. InvalidUpdateError가 난다(LangGraph 기초 8번).
#   "At key 'answers': Can receive only one value per step." 두 노드가 같은 단계에서 같은 키에 썼기 때문이다.
# KEYWORD를 "어제 발표된 AI 뉴스"로 바꿔 보라. 두 모델 모두 실시간 정보는 확인할 수 없다고 답한다. 검색이 아니라 학습한 지식에서 답하기 때문이다.
