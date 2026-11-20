"""LangGraph 기초 19: custom stream — 노드가 실행 도중에 직접 값을 내보내고, 호출자가 stream으로 받는다.

13번과 달라진 점
  13번의 updates·values는 노드가 "끝난 뒤" 프레임워크가 만들어 주는 값이다. 노드 안에서 무슨 일이 일어나는지는 보이지 않는다.
    API 호출을 시작했는지, 몇 번째 재시도인지, 긴 작업이 어디까지 진행됐는지는 노드만 안다.
  노드 안에서 get_stream_writer()로 writer를 얻어 writer(값)을 호출하면, 그 값이 즉시 stream_mode="custom"으로 전달된다.
    값은 어떤 파이썬 객체든 된다. 이 파일은 종류(event)를 담은 dict로 통일한다.
    17번의 runtime.stream_writer와 같은 함수다. 매개변수 writer: StreamWriter로 받아도 된다.
  stream_mode=["custom", "updates"]로 함께 받으면 노드 안의 이벤트와 노드가 끝난 뒤의 갱신이 시간 순서로 섞여 온다.
  invoke로 실행하거나 stream_mode에 "custom"이 없으면 writer 호출은 조용히 무시된다. 노드 코드를 고칠 필요가 없다.
  그래프 밖에서 get_stream_writer()를 부르면 RuntimeError다. 노드가 실행되는 동안에만 쓸 수 있다.

실행 결과에서 확인할 것
  fetch가 내보낸 api_start·api_end가 fetch의 updates보다 먼저 온다. 노드가 끝나기 전에 받은 것이다.
  invoke 결과에는 custom 값이 없다. 최종 State만 돌아온다.

왜 필요한가
  runtime.py의 emit()은 step_start·step_end 같은 단계 이벤트와 tool_start·tool_end·retry 같은 노드 안 이벤트를 .trace.jsonl에 적는다.
  13번의 updates·values가 단계 이벤트에 대응한다면, 노드 안 이벤트에 대응하는 것이 custom stream이다.
  두 종류를 한 흐름으로 받아 화면에 진행 상황을 보여 주거나 파일에 기록하는 것이 Observability의 LangGraph식 구현이다.
  async 그래프(12번)에서는 async for ... in graph.astream(..., stream_mode="custom")으로 같은 값을 받는다.

실행: uv run python src/refund_agent/langgraph_basics/19_custom_stream.py
"""
import time
from typing import Any, TypedDict

from langgraph.config import get_stream_writer
from langgraph.graph import StateGraph, START, END
from langgraph.graph.state import CompiledStateGraph
from langgraph.types import StreamWriter

# [그래프]
#   START → fetch → report → END
#   fetch는 실행 중에 api_start·api_end를, report는 progress를 내보낸다. 둘 다 State가 아니다.


# 1. State
class State(TypedDict):
    order_id: str  # 입력.
    status: str    # fetch가 쓴다.
    message: str   # report가 쓴다.


class StateUpdate(TypedDict, total=False):
    status: str
    message: str


# 2. Node: 반환값은 그대로 부분 갱신이고, 중간 이벤트는 writer로 따로 내보낸다.
def fetch(state: State) -> StateUpdate:
    writer: StreamWriter = get_stream_writer()
    writer({"event": "api_start", "name": "get_order", "order_id": state["order_id"]})
    time.sleep(0.1)  # 주문 API 호출을 흉내 낸다
    writer({"event": "api_end", "name": "get_order", "elapsed_ms": 100})
    return {"status": "delivered"}


def report(state: State) -> StateUpdate:
    writer: StreamWriter = get_stream_writer()
    for i in range(1, 4):
        writer({"event": "progress", "step": i, "of": 3})  # 긴 작업의 진행 상황을 흉내 낸다
    return {"message": f"{state['order_id']}: {state['status']}"}


# 3. Graph
builder: StateGraph[State] = StateGraph(State)

builder.add_node("fetch", fetch)
builder.add_node("report", report)

builder.add_edge(START, "fetch")
builder.add_edge("fetch", "report")
builder.add_edge("report", END)

graph: CompiledStateGraph[State] = builder.compile()

# 4. 실행: 같은 그래프를 세 방식으로 돌려 받는 값을 비교한다.
initial: State = {"order_id": "ORD-1001", "status": "", "message": ""}

# custom: 노드가 writer로 내보낸 값만 온다.
print("[custom]")
chunk: Any
for chunk in graph.stream(initial, stream_mode="custom"):
    print(chunk)
# [custom]
# {'event': 'api_start', 'name': 'get_order', 'order_id': 'ORD-1001'}
# {'event': 'api_end', 'name': 'get_order', 'elapsed_ms': 100}
# {'event': 'progress', 'step': 1, 'of': 3}
# {'event': 'progress', 'step': 2, 'of': 3}
# {'event': 'progress', 'step': 3, 'of': 3}

# custom + updates: 노드 안의 이벤트와 노드가 끝난 뒤의 갱신이 시간 순서로 섞인다.
print("[custom + updates]")
for mode, chunk in graph.stream(initial, stream_mode=["custom", "updates"]):
    print(f"{mode:7} {chunk}")
# [custom + updates]
# custom  {'event': 'api_start', 'name': 'get_order', 'order_id': 'ORD-1001'}
# custom  {'event': 'api_end', 'name': 'get_order', 'elapsed_ms': 100}
# updates {'fetch': {'status': 'delivered'}}                ← fetch가 끝난 뒤
# custom  {'event': 'progress', 'step': 1, 'of': 3}
# custom  {'event': 'progress', 'step': 2, 'of': 3}
# custom  {'event': 'progress', 'step': 3, 'of': 3}
# updates {'report': {'message': 'ORD-1001: delivered'}}

# invoke: writer 호출은 무시되고 최종 State만 돌아온다.
print("[invoke]")
print(graph.invoke(initial))
# [invoke]
# {'order_id': 'ORD-1001', 'status': 'delivered', 'message': 'ORD-1001: delivered'}

# 파일 맨 아래에 get_stream_writer()("test")를 추가해 보라. 노드 밖이라 RuntimeError가 난다.
# stream_mode=["custom", "updates"]에서 "custom"을 빼 보라. custom 줄만 사라지고 노드는 그대로 실행된다.
