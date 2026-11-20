"""LangGraph 기초 18: SqliteSaver — 체크포인트를 파일에 남겨, 프로세스를 다시 시작해도 멈춘 자리에서 이어간다.

10·11번과 달라진 점
  InMemorySaver는 파이썬 객체 안에 기록을 보관한다. 프로세스가 끝나면 모든 체크포인트가 사라진다.
  SqliteSaver는 같은 기록을 SQLite 파일에 쓴다. 새 프로세스가 같은 파일을 열면 같은 thread_id의 기록이 그대로 보인다.
  그래프 코드는 compile(checkpointer=...)에 넣는 객체 하나만 다르다. 노드·간선·invoke 방법은 11번과 같다.
  SqliteSaver.from_conn_string(경로)는 with 문으로 쓴다. 블록을 나가면 DB 연결이 닫힌다.
    그래서 compile과 실행을 with 블록 안에서 한다. ":memory:"를 넣으면 InMemorySaver처럼 메모리에만 남는다.
  별도 패키지 langgraph-checkpoint-sqlite가 필요하다(pyproject.toml에 추가했다). Postgres용은 langgraph-checkpoint-postgres다.

이 파일의 실행 방식
  "프로세스 재시작"을 보여 줘야 하므로 한 파일을 세 번, 각각 다른 프로세스로 실행한다.
    start  : 그래프를 실행해 interrupt에서 멈춘 채 프로세스를 끝낸다. 체크포인트가 파일에 남는다.
    resume : 새 프로세스에서 같은 파일을 열고 Command(resume="yes")로 재개한다.
    memory : 비교용. InMemorySaver로 같은 재개를 시도한다. 기록이 없어 실패한다.
  인자 없이 실행하면 세 단계를 자식 프로세스로 차례로 실행한다. 직접 해 보려면 인자를 하나씩 주어 실행한다.
    uv run python src/refund_agent/langgraph_basics/18_sqlite_checkpoint.py start
    uv run python src/refund_agent/langgraph_basics/18_sqlite_checkpoint.py resume

실행 결과에서 확인할 것
  resume 프로세스는 invoke 전에 get_state로 next=('confirm',)을 읽는다. 자기가 만들지 않은 기록을 파일에서 복원한 것이다.
  재개 뒤의 체크포인트는 start가 남긴 것 위에 쌓인다. 두 프로세스의 기록이 한 thread에 이어진다.
  memory는 next=()이고 values={}다. 여기에 Command(resume=)를 주면 빈 입력으로 START부터 실행해 KeyError가 난다.

주의할 점
  체크포인트 파일에는 State 전체가 그대로 담긴다. 주문번호·고객 정보가 들어 있다면 파일 자체가 보호 대상이다.
  실습 파일은 artifacts/ 아래에 만들고 start 단계에서 지운 뒤 새로 만든다.

왜 필요한가
  runtime.py의 save()/load_checkpoint()와 --resume은 "프로세스가 끝나도 남는 체크포인트"를 파일로 직접 구현한 것이다.
  langgraph_version.py는 InMemorySaver를 쓰므로 LangGraph 체크포인트가 프로세스와 함께 사라지고, 재개는 파일 체크포인트에 의존한다.
  SqliteSaver로 바꾸면 LangGraph 체크포인트만으로도 재개할 수 있다. 두 체크포인트의 수명 차이가 6단계 비교의 질문이다.

실행: uv run python src/refund_agent/langgraph_basics/18_sqlite_checkpoint.py
"""
import subprocess
import sys
from pathlib import Path
from typing import Any, Literal, TypedDict

from langchain_core.runnables import RunnableConfig
from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.graph import StateGraph, START, END
from langgraph.graph.state import CompiledStateGraph
from langgraph.types import Command, interrupt

# [그래프] 11번과 같다.
#   START → confirm ─┬─ goto="refund" (답이 "yes") → refund → END
#            │        └─ goto="cancel" (그 외)      → cancel → END
#            └─ interrupt: 여기서 멈추고 프로세스를 끝낸다. 새 프로세스가 Command(resume=답)으로 재개한다.

DB_PATH = Path("artifacts") / "langgraph_basics_18.sqlite"  # main.py의 --output 기본 폴더와 같은 곳
thread: RunnableConfig = {"configurable": {"thread_id": "ORD-1001"}}


# 1. State
class State(TypedDict):
    order_id: str  # 입력. confirm이 질문에 쓴다.
    decision: str  # confirm이 사용자의 답을 쓴다.
    message: str   # refund 또는 cancel이 쓴다.


class StateUpdate(TypedDict, total=False):
    decision: str
    message: str


# 2. Node: 11번과 같다.
def confirm(state: State) -> Command[Literal["refund", "cancel"]]:
    print("confirm 실행")
    answer: str = interrupt(f"{state['order_id']} 환불을 진행할까요? (yes/no)")
    next_node: Literal["refund", "cancel"] = "refund" if answer == "yes" else "cancel"
    return Command(update={"decision": answer}, goto=next_node)


def refund(state: State) -> StateUpdate:
    print("refund 실행")
    return {"message": f"{state['order_id']} 환불을 처리했습니다."}


def cancel(state: State) -> StateUpdate:
    print("cancel 실행")
    return {"message": f"{state['order_id']} 환불을 취소했습니다."}


# 3. Graph: checkpointer만 바꿔 끼울 수 있도록 함수로 만든다.
def build(checkpointer: BaseCheckpointSaver[Any]) -> CompiledStateGraph[State]:
    builder: StateGraph[State] = StateGraph(State)
    builder.add_node("confirm", confirm)
    builder.add_node("refund", refund)
    builder.add_node("cancel", cancel)
    builder.add_edge(START, "confirm")
    builder.add_edge("refund", END)
    builder.add_edge("cancel", END)
    return builder.compile(checkpointer=checkpointer)


# 4. 실행: 세 단계를 각각 다른 프로세스에서 실행한다.
def start() -> None:
    DB_PATH.parent.mkdir(exist_ok=True)
    DB_PATH.unlink(missing_ok=True)  # 이전 실습의 기록을 지우고 처음부터 시작한다
    with SqliteSaver.from_conn_string(str(DB_PATH)) as saver:
        graph = build(saver)
        paused: dict[str, Any] = graph.invoke({"order_id": "ORD-1001", "decision": "", "message": ""}, thread)
        print(paused["__interrupt__"][0].value)
        print("next:", graph.get_state(thread).next)
    print(f"프로세스 종료. 체크포인트 파일: {DB_PATH}")


def resume() -> None:
    with SqliteSaver.from_conn_string(str(DB_PATH)) as saver:  # 같은 파일을 다시 연다
        graph = build(saver)
        print("파일에서 복원한 next:", graph.get_state(thread).next)
        print(graph.invoke(Command(resume="yes"), thread))
        print("체크포인트 수:", len(list(graph.get_state_history(thread))))


def memory() -> None:
    graph = build(InMemorySaver())  # 새 프로세스의 새 객체. 이전 기록이 없다.
    snapshot = graph.get_state(thread)
    print("next:", snapshot.next, "values:", snapshot.values)
    try:
        graph.invoke(Command(resume="yes"), thread)
    except KeyError as exc:
        print(f"재개 실패: KeyError {exc}  ← 멈춘 자리를 몰라 빈 State로 confirm을 실행했다")


if __name__ == "__main__":
    mode = sys.argv[1] if len(sys.argv) > 1 else "all"
    if mode == "all":
        for step in ("start", "resume", "memory"):
            print(f"\n[{step}] 새 프로세스", flush=True)
            subprocess.run([sys.executable, __file__, step], check=True)
    else:
        {"start": start, "resume": resume, "memory": memory}[mode]()

# [start] 새 프로세스
# confirm 실행
# ORD-1001 환불을 진행할까요? (yes/no)
# next: ('confirm',)
# 프로세스 종료. 체크포인트 파일: artifacts\langgraph_basics_18.sqlite
#
# [resume] 새 프로세스
# 파일에서 복원한 next: ('confirm',)        ← 다른 프로세스가 남긴 기록을 파일에서 읽었다
# confirm 실행                               ← 11번처럼 confirm이 처음부터 다시 실행된다
# refund 실행
# {'order_id': 'ORD-1001', 'decision': 'yes', 'message': 'ORD-1001 환불을 처리했습니다.'}
# 체크포인트 수: 4
#
# [memory] 새 프로세스
# next: () values: {}                        ← InMemorySaver에는 아무 기록이 없다
# confirm 실행
# 재개 실패: KeyError 'order_id'  ← 멈춘 자리를 몰라 빈 State로 confirm을 실행했다

# resume을 한 번 더 실행해 보라. 이미 END까지 끝난 thread라 confirm·refund 없이 저장된 State만 돌아온다(10번의 None 입력과 같다).
# start 없이 resume만 실행해 보라. 파일은 새로 만들어지지만 기록이 없어 memory와 같은 KeyError가 난다.
