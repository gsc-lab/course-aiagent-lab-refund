"""LangGraph 기초 17: Context — 설정·의존성처럼 "실행 중 바뀌지 않는 값"을 State 밖에서 노드에 전달한다.

1~16번과 달라진 점
  지금까지 노드가 읽을 수 있는 것은 State뿐이었다. API 주소나 담당자 이름 같은 설정도 쓰려면 State에 넣어야 했다.
  StateGraph(State, context_schema=Context)로 두 번째 스키마를 선언하고, invoke(입력, context=Context(...))로 값을 넘긴다.
    노드는 그 값을 runtime.context로 읽는다. State와 달리 노드가 바꿀 수 없고 체크포인트에도 저장되지 않는다.
  노드가 매개변수 runtime: Runtime[Context]를 추가로 선언하면 LangGraph가 실행할 때 채워 준다.
    매개변수 이름이 runtime이어야 한다. 이름을 보고 주입하므로 rt처럼 바꾸면 TypeError가 난다.
    Runtime에는 context 외에 store(장기 저장소), stream_writer(19번) 같은 실행 환경이 함께 들어 있다.
    langgraph.runtime.Runtime은 runtime.py의 Runtime 클래스와 이름만 같은 다른 것이다.
  같은 입력에 context만 바꿔 두 번 실행한다. 그래프와 State는 그대로인데 결과가 달라진다.

State와 Context의 구분
  State  : 실행하면서 바뀌는 데이터. 노드가 쓰고, 체크포인트에 저장되고, 15번처럼 과거 기록에 남는다.
  Context: 실행 동안 고정된 값. API 주소·시간 제한·사용자 정보·클라이언트 객체처럼 노드가 읽기만 하는 것.
  설정을 State에 넣어도 동작은 한다. 하지만 체크포인트마다 복사되고, 클라이언트 객체처럼 직렬화할 수 없는 값은 넣을 수 없다.
  (thread_id를 담는 config={"configurable": ...}에 설정을 끼워 넣는 옛 방식도 있다. 지금은 context_schema를 쓴다.)

왜 필요한가
  state.py의 Policy(frozen dataclass)가 Context에 해당하는 값이다. 실행 중 바뀌지 않고 노드가 읽기만 한다.
  langgraph_version.py는 wrap() 클로저로 runtime 객체를 노드 안에 잡아 둔다. 동작하지만 노드가 특정 객체에 묶인다.
  context_schema를 쓰면 노드는 독립된 함수로 남고, 테스트에서 모의 API 주소를 넣는 식으로 호출마다 설정을 바꿀 수 있다.

실행: uv run python src/refund_agent/langgraph_basics/17_context.py
"""
from dataclasses import dataclass
from typing import TypedDict, cast

from langgraph.graph import StateGraph, START, END
from langgraph.graph.state import CompiledStateGraph
from langgraph.runtime import Runtime

# [그래프]
#   START → lookup → respond → END
#   context {api_url, operator}: 두 노드가 읽는다. State가 아니므로 결과 dict에 나오지 않는다.


# 1. State: 실행하면서 바뀌는 데이터
class State(TypedDict):
    order_id: str  # 입력.
    amount: int    # lookup이 쓴다.
    message: str   # respond가 쓴다.


class StateUpdate(TypedDict, total=False):
    amount: int
    message: str


# Context: 실행 동안 바뀌지 않는 설정. 노드는 읽기만 하므로 frozen으로 선언해 실수로 바꾸는 것을 막는다.
@dataclass(frozen=True)
class Context:
    api_url: str   # 주문 API 주소. 실제 서버·로컬 모의 서버·테스트 더미를 바꿔 끼운다.
    operator: str  # 담당자 이름. 응답 메시지에 붙인다.


# 2. Node: 두 번째 매개변수 runtime으로 Context를 받는다. 이름은 반드시 runtime이다.
def lookup(state: State, runtime: Runtime[Context]) -> StateUpdate:
    url = f"{runtime.context.api_url}/orders/{state['order_id']}"
    print(f"GET {url}")  # 실제 호출 대신 주소만 출력한다
    return {"amount": 50000}


def respond(state: State, runtime: Runtime[Context]) -> StateUpdate:
    return {"message": f"[{runtime.context.operator}] {state['order_id']} 주문 금액은 {state['amount']}원입니다."}


# 3. Graph: context_schema로 Context 타입을 알려 준다. 타입 인자도 [State, Context] 둘이 된다.
builder: StateGraph[State, Context] = StateGraph(State, context_schema=Context)

builder.add_node("lookup", lookup)
builder.add_node("respond", respond)

builder.add_edge(START, "lookup")
builder.add_edge("lookup", "respond")
builder.add_edge("respond", END)

# 4. 실행: 같은 입력에 context만 바꿔 넣는다.
graph: CompiledStateGraph[State, Context] = builder.compile()
initial: State = {"order_id": "ORD-1001", "amount": 0, "message": ""}

print(cast(State, graph.invoke(initial, context=Context(api_url="http://localhost:8000", operator="민수"))))
# GET http://localhost:8000/orders/ORD-1001
# {'order_id': 'ORD-1001', 'amount': 50000, 'message': '[민수] ORD-1001 주문 금액은 50000원입니다.'}

print(cast(State, graph.invoke(initial, context=Context(api_url="http://mock-api", operator="테스트"))))
# GET http://mock-api/orders/ORD-1001
# {'order_id': 'ORD-1001', 'amount': 50000, 'message': '[테스트] ORD-1001 주문 금액은 50000원입니다.'}

# context를 빼고 graph.invoke(initial)을 실행해 보라. runtime.context가 None이라 lookup에서 AttributeError가 난다.
# lookup의 매개변수 이름 runtime을 rt로 바꿔 보라. 이름으로 주입하므로 "missing 1 required positional argument: 'rt'" TypeError가 난다.
# context에 Context(...) 대신 {"api_url": ..., "operator": ...} dict를 넘겨도 된다. LangGraph가 Context로 변환한다.
