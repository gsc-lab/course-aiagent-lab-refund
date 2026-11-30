"""LangGraph 기초 20: input/output schema — 그래프가 받는 값, 내보내는 값, 노드가 읽는 값을 스키마로 따로 정한다.

1~19번과 달라진 점
  지금까지는 State 하나가 입력·내부 데이터·결과를 모두 겸했다. 그래서 invoke에 amount=0, message=""처럼
    호출자가 채울 필요 없는 값까지 넣었고, 결과 dict에도 내부 계산용 값이 모두 나왔다.
  StateGraph(State, input_schema=InputState, output_schema=OutputState)로 스키마를 셋으로 나눈다.
    InputState : invoke가 받는 키. 호출자는 order_id만 넘긴다.
    OutputState: invoke가 돌려주는 키. 호출자는 message만 받는다.
    State      : 노드들이 주고받는 내부 데이터 전체.

채널: 스키마들이 공유하는 저장소
  LangGraph는 State를 키마다 하나씩 있는 "채널"에 나눠 저장한다. 스키마는 그 채널들을 들여다보는 창이다.
  채널 목록은 그래프를 만들 때 정해진다. 실행 중에는 늘지 않는다.
    StateGraph(...)에 넘긴 스키마 셋의 키를 모두 모은다(합집합). 같은 이름의 키는 같은 채널이다.
    add_node할 때 노드의 state 매개변수 타입에 새 키가 있으면 그 키도 채널로 등록한다(아래 Fetched의 raw).
  실행 중에 바뀌는 것은 채널의 값이다.
    아직 아무도 쓰지 않은 채널은 비어 있고, 노드가 받는 dict에 그 키가 아예 없다. 값이 None인 것이 아니다.
    reducer가 있는 채널(logs)은 처음부터 빈 값([])을 갖는다.

읽기와 쓰기의 규칙
  읽기: 노드는 state 매개변수의 타입에 선언된 키만 받는다. 같은 채널이라도 타입에 없으면 보이지 않는다.
        LangGraph는 add_node할 때 그 타입의 키 이름을 읽어 두고, 호출할 때 같은 이름의 채널 값만 모아 dict로 넘긴다.
        타입은 아무 TypedDict나 쓸 수 있다. StateGraph(...)에 넘긴 스키마일 필요가 없다(아래 Fetched).
        고르는 기준은 키 이름뿐이다. amount: int라고 선언해도 값이 int인지는 검사하지 않는다.
  쓰기: 반환 dict의 키는 매개변수 타입과 무관하다. 그래프에 등록된 채널이면 어디든 쓸 수 있다.
        등록되지 않은 키는 오류 없이 버려진다. 키 이름을 틀려도 알려 주지 않으니 주의한다.
  입력: invoke에 넘긴 dict에서 InputState에 있는 키만 채널에 쓴다.
  출력: 실행이 끝나면 OutputState에 있는 키 중 값이 있는 것만 돌려준다. 선언했다고 값이 보장되지는 않는다.

왜 필요한가
  호출자와의 약속(입력·출력)과 내부 구현(State)을 분리한다. 내부 키를 바꿔도 호출하는 쪽 코드는 그대로다.
  원본 응답이나 중간 계산값처럼 밖에 내보내면 안 되는 값을 결과에서 빼는 방법이기도 하다.
  노드마다 필요한 키만 받게 하면 그 노드가 무엇에 의존하는지 매개변수 타입만 보고 알 수 있다.

실행: uv run python src/refund_agent/langgraph_basics/20_input_output_schema.py
"""
from operator import add
from typing import Annotated, TypedDict, cast

from langgraph.graph import StateGraph, START, END
from langgraph.graph.state import CompiledStateGraph

# [그래프]
#   START → fetch → parse → respond → END
#   채널:    order_id  raw  amount  message  refund_id  logs
#   fetch    읽음      씀                               씀
#   parse              읽음 씀                          씀
#   respond  읽음           읽음    씀                  읽음·씀
#   입력     InputState                                           (order_id)
#   출력                            OutputState                   (message, refund_id)


# 1. 스키마 셋. 키 이름이 같으면 같은 채널을 가리킨다.
class InputState(TypedDict):
    order_id: str  # 호출자가 넘기는 유일한 값.


class OutputState(TypedDict):
    message: str    # respond가 쓴다.
    refund_id: str  # 아무 노드도 쓰지 않는다. 그래서 결과에 나오지 않는다.


class State(TypedDict):
    order_id: str                    # InputState와 같은 채널.
    amount: int                      # parse가 쓴다.
    message: str                     # OutputState와 같은 채널.
    logs: Annotated[list[str], add]  # reducer가 있어 처음부터 []다.


# 위 State는 "키 이름이 같으면 같은 채널"임을 보이려고 order_id·message를 다시 적었다.
# 실무에서는 State가 입력·출력 스키마를 상속하고 내부 전용 키만 추가하는 형태를 많이 쓴다.
#
#   class State(InputState, OutputState):  # order_id, message, refund_id를 물려받는다
#       amount: int
#       logs: Annotated[list[str], add]
#
# 같은 키를 두 번 적지 않으므로 스키마마다 타입이 어긋날 일이 없고, 입력·출력이 State의 일부라는 관계가 코드에 드러난다.
# 위 State와 달리 refund_id도 State의 키가 된다. 채널 목록과 실행 결과는 같다.


# 노드 둘 사이에서만 쓰는 스키마. StateGraph(...)에는 넘기지 않는다. add_node할 때 raw 채널이 등록된다.
class Fetched(TypedDict):
    raw: str  # 주문 API의 원본 응답. fetch가 쓰고 parse가 읽는다.


# 2. Node: 매개변수 타입이 "무엇을 읽는가"를 정한다. 받은 dict를 그대로 출력해 확인한다.
def fetch(state: InputState) -> dict[str, object]:
    print("fetch가 받은 값  :", state)
    # raw, logs는 InputState에 없지만 채널이 있으므로 쓸 수 있다. debug는 채널이 없어 버려진다.
    return {"raw": f"{state['order_id']}|50000", "logs": ["fetch"], "debug": "버려지는 값"}


def parse(state: Fetched) -> dict[str, object]:
    print("parse가 받은 값  :", state)
    return {"amount": int(state["raw"].split("|")[1]), "logs": ["parse"]}


def respond(state: State) -> dict[str, object]:
    print("respond가 받은 값:", state)
    return {"message": f"{state['order_id']} 주문 {state['amount']}원을 환불했습니다.", "logs": ["respond"]}


# 3. Graph: 타입 인자는 [State, Context, Input, Output] 순서다. Context는 쓰지 않으므로 None.
builder: StateGraph[State, None, InputState, OutputState] = StateGraph(
    State, input_schema=InputState, output_schema=OutputState
)
print("스키마 셋의 채널  :", sorted(builder.channels))
# 스키마 셋의 채널  : ['amount', 'logs', 'message', 'order_id', 'refund_id']

builder.add_node("fetch", fetch)
builder.add_node("parse", parse)
builder.add_node("respond", respond)
print("add_node 뒤의 채널:", sorted(builder.channels))
# add_node 뒤의 채널: ['amount', 'logs', 'message', 'order_id', 'raw', 'refund_id']   ← parse의 Fetched에서 raw가 추가됐다

builder.add_edge(START, "fetch")
builder.add_edge("fetch", "parse")
builder.add_edge("parse", "respond")
builder.add_edge("respond", END)

# 4. 실행: 입력은 order_id 하나다. amount=0, message=""를 채울 필요가 없다.
graph: CompiledStateGraph[State, None, InputState, OutputState] = builder.compile()

print(cast(OutputState, graph.invoke({"order_id": "ORD-1001"})))
# fetch가 받은 값  : {'order_id': 'ORD-1001'}
#   ← logs 채널에는 []가 있지만 InputState에 없으므로 보이지 않는다
# parse가 받은 값  : {'raw': 'ORD-1001|50000'}
#   ← Fetched에 선언한 raw만 받는다. order_id는 채널에 있어도 보이지 않는다
# respond가 받은 값: {'order_id': 'ORD-1001', 'amount': 50000, 'logs': ['fetch', 'parse']}
#   ← State의 키 넷 중 message가 없다. 아직 아무도 쓰지 않았기 때문이다. raw·debug는 State에 없어 보이지 않는다
# {'message': 'ORD-1001 주문 50000원을 환불했습니다.'}
#   ← OutputState의 키만 나온다. refund_id는 선언했지만 쓴 노드가 없어 키 자체가 없다. amount·logs·raw는 걸러졌다

# 등록된 채널에는 debug가 없다. fetch가 반환한 debug는 저장되지 않았다.
print("debug 채널:", "debug" in graph.channels)
# debug 채널: False

# invoke에 {"order_id": "ORD-1001", "amount": 999}를 넘겨 보라. amount는 InputState에 없어 채널에 쓰이지 않는다.
#   respond가 받는 amount는 여전히 parse가 쓴 50000이다.
# parse의 매개변수 타입을 State로 바꿔 보라. raw가 보이지 않아 KeyError: 'raw'가 난다. raw 채널도 등록되지 않는다.
# parse에서 int(...)를 빼고 문자열 그대로 반환해 보라. 오류 없이 respond가 'amount': '50000'을 받는다.
#   State에 amount: int라고 적었지만 LangGraph는 키 이름만 보고 값의 타입은 검사하지 않는다.
# respond의 매개변수 타입을 amount: int 하나만 있는 새 TypedDict로 바꿔 보라. respond는 {'amount': 50000}만 받는다.
#   order_id가 보이지 않아 KeyError: 'order_id'가 난다. amount는 이미 있는 채널이라 채널 목록은 그대로다.
# respond에서 state["message"]를 읽어 보라. 값이 없는 채널은 키가 없으므로 KeyError가 난다.
# output_schema=OutputState를 빼 보라. 결과가 State 전체(order_id, amount, message, logs)로 바뀐다. raw는 State에 없어 여전히 빠진다.
