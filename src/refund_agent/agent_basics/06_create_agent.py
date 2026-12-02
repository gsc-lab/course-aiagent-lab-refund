"""Agent 기초 06: create_agent — 05번의 Agent 루프를 한 줄로 만들고, 되돌릴 수 없는 Tool 앞에 사람 승인을 붙인다.

05번과 달라진 점
  05번은 Agent 루프를 while로 직접 돌렸다. create_agent(model, tools)는 그 루프를 만들어 준다.
    bind_tools, tool_calls 검사, Tool 실행, ToolMessage 붙이기, 다시 요청하기가 모두 안에 들어 있다.
    돌려주는 것은 컴파일된 LangGraph 그래프다. invoke·stream·checkpointer·interrupt를 LangGraph 기초에서 익힌 대로 쓴다.
    입력과 결과는 {"messages": [...]}다. 결과의 messages가 05번의 messages 리스트와 같다.
  메일을 보내는 Tool(send_email)을 추가한다. 05번의 Tool은 조회뿐이라 틀려도 다시 물으면 됐다.
    보낸 메일은 되돌릴 수 없고, 받는 사람과 본문은 모델이 정한다. 그래서 보내기 직전에 사람이 내용을 보고 승인해야 한다.

middleware
  Agent 루프의 정해진 지점(모델 호출 전후, Tool 호출 전후)에 끼워 넣는 처리다. create_agent의 middleware 인자에 리스트로 준다.
  HumanInTheLoopMiddleware(interrupt_on={"send_email": True})는 모델이 send_email을 요청하면 Tool을 실행하기 전에 멈춘다.
    승인이 필요한 Tool을 Tool 밖에서 선언한다. send_email은 평범한 함수 그대로고, 조회 Tool은 멈추지 않고 실행된다.

승인의 흐름 (LangGraph 기초 10·11번의 checkpointer와 interrupt가 안에서 쓰인다)
  1) 모델이 send_email을 요청하면 그래프가 멈추고 invoke가 돌아온다. 결과의 "__interrupt__"에 승인 요청이 들어 있다.
     승인 요청의 action_requests가 실행하려는 호출의 목록이다. 항목마다 name(Tool 이름)과 args(인자)가 있다. 메일은 아직 나가지 않았다.
  2) 호출자가 그 내용을 사람에게 보여 주고 결정을 받는다. 이 동안 실행 중인 코드는 없다. 상태는 checkpointer에 있다.
  3) 같은 thread_id로 invoke(Command(resume={"decisions": [결정, ...]}))을 호출한다. 결정은 action_requests와 같은 순서로 하나씩 준다.
       {"type": "approve"}                    그대로 실행한다.
       {"type": "reject", "message": 이유}    실행하지 않는다. 이유가 ToolMessage로 모델에게 가고, 모델이 사용자에게 알린다.
       {"type": "edit", "edited_action": {"name": Tool 이름, "args": 고친 인자}}   사람이 고친 인자로 실행한다.

왜 while에 input()을 넣는 것으로는 부족한가
  터미널 프로그램이면 Tool 실행 앞에 input("보낼까요? ")을 넣으면 된다. 프로그램이 그 줄에 멈춰 서서 기다린다.
  웹 서버에서는 그렇게 기다릴 수 없다. 요청을 받은 함수는 응답을 돌려주고 끝나야 하고, 승인은 나중에 다른 요청으로 온다.
  그러려면 멈춘 지점까지의 메시지를 저장하고, 함수를 끝내고, 승인이 오면 저장한 지점부터 이어 가야 한다. 위의 1)~3)이 그것이다.

실행: uv run python src/refund_agent/agent_basics/06_create_agent.py
"""
from typing import Any

from dotenv import load_dotenv
from langchain.agents import create_agent
from langchain.agents.middleware import HumanInTheLoopMiddleware
from langchain.chat_models import init_chat_model
from langchain.messages import AIMessage, AnyMessage, HumanMessage, ToolMessage
from langchain.tools import BaseTool, tool
from langchain_core.language_models import BaseChatModel
from langchain_core.runnables import RunnableConfig
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.types import Command

load_dotenv()

MODEL = "anthropic:claude-haiku-5-5"

# 가짜 학과 DB. 05번과 같다. 이름과 주소는 지어낸 것이다.
STUDENTS: dict[int, int] = {1: 32, 2: 28, 3: 25}  # 학년 → 학생 수
PROFESSORS: list[dict[str, Any]] = [
    {"name": "김하늘", "grade": 1},
    {"name": "이도윤", "grade": 2},
    {"name": "박서연", "grade": 3},
]
EMAILS: dict[str, str] = {
    "김하늘": "haneul.kim@example.com",
    "이도윤": "doyun.lee@example.com",
    "박서연": "seoyeon.park@example.com",
}
SENT: list[dict[str, str]] = []  # 가짜 보낸편지함. 실제로 메일을 보내지는 않는다.


# 1. Tool: 조회 셋은 05번과 같다.
@tool
def get_student_count(grade: int) -> int:
    """학년을 받아 그 학년의 학생 수를 조회한다."""
    print(f"    (실행) get_student_count({grade!r})")
    return STUDENTS[grade]


@tool
def get_professors() -> list[dict[str, Any]]:
    """학과 교수 목록을 조회한다. 각 항목은 name(교수 이름)과 grade(담당 학년)이다."""
    print("    (실행) get_professors()")
    return PROFESSORS


@tool
def get_professor_email(name: str) -> str:
    """교수 이름으로 그 교수의 이메일 주소를 조회한다."""
    print(f"    (실행) get_professor_email({name!r})")
    return EMAILS[name]


# 되돌릴 수 없는 Tool. 함수 안에는 승인에 관한 코드가 없다. 승인은 아래 middleware가 맡는다.
@tool
def send_email(to: str, subject: str, body: str) -> str:
    """이메일을 보낸다. to는 받는 사람의 이메일 주소, subject는 제목, body는 본문이다."""
    print(f"    (실행) send_email(to={to!r})")
    SENT.append({"to": to, "subject": subject, "body": body})
    return f"{to}에게 메일을 보냈다."


tools: list[BaseTool] = [get_student_count, get_professors, get_professor_email, send_email]
model: BaseChatModel = init_chat_model(MODEL, max_tokens=1000)

# 2. Agent: 05번의 bind_tools와 while 루프가 이 한 번의 호출에 들어 있다.
#    middleware가 send_email 앞에서 멈추게 하고, checkpointer가 멈춘 자리를 기억한다. 승인을 쓰려면 checkpointer가 필수다.
agent = create_agent(
    model,
    tools,
    middleware=[HumanInTheLoopMiddleware(interrupt_on={"send_email": True})],
    checkpointer=InMemorySaver(),
)


def show(messages: list[AnyMessage]) -> None:
    """메시지들을 한 줄씩 요약해 본다."""
    for msg in messages:
        extra = ""
        if isinstance(msg, AIMessage):
            extra = f" tool_calls={[c['name'] for c in msg.tool_calls]}"
        elif isinstance(msg, ToolMessage):
            extra = f" name={msg.name} status={msg.status}"
        print(f"  {msg.type:<6} text={msg.text[:44]!r}{extra}")


# 3. 만들어진 그래프. model 노드와 tools 노드가 05번의 while 루프고, 그 사이에 middleware의 노드가 끼어 있다.
print("[1. 그래프] create_agent가 돌려준 것은 LangGraph 그래프다.")
print("  노드:", [name for name in agent.get_graph().nodes if not name.startswith("__")])

# 4. 실행 1: 05번과 같은 질문. 조회 Tool만 쓰므로 멈추지 않고 끝난다. thread_id는 checkpointer가 있어서 필요하다.
thread_1: RunnableConfig = {"configurable": {"thread_id": "1"}}

print("\n[2. 조회만] 05번의 while 루프와 같은 순서로 메시지가 쌓인다.")
result: dict[str, Any] = agent.invoke(
    {"messages": [HumanMessage("1학년 학생 수와 1학년 담당 교수의 이메일 주소를 알려줘.")]}, thread_1
)
show(result["messages"])
print("  '__interrupt__' in result:", "__interrupt__" in result)

# 5. 실행 2: 메일 발송을 요청하고 승인한다.
MAIL_REQUEST = "1학년 담당 교수님께 '내일 오후 3시에 면담 가능하신가요?'라고 메일 보내줘."
thread_2: RunnableConfig = {"configurable": {"thread_id": "2"}}

# 1차 invoke: 교수 목록 → 이메일 조회까지 진행하고, 모델이 send_email을 요청한 자리에서 멈춘다.
print("\n[3. 메일 요청] 조회 Tool은 그냥 실행되고, send_email 앞에서 멈춘다.")
paused: dict[str, Any] = agent.invoke({"messages": [HumanMessage(MAIL_REQUEST)]}, thread_2)
show(paused["messages"])
action: dict[str, Any] = paused["__interrupt__"][0].value["action_requests"][0]  # 사람에게 보여 줄 내용
print("  승인 요청  name   :", action["name"])
print("             to     :", action["args"]["to"])
print("             subject:", action["args"]["subject"])
print("             body   :", repr(action["args"]["body"][:50]), "...")
print("  next:", agent.get_state(thread_2).next, "| 보낸 메일:", len(SENT), "통")
# 여기서 invoke는 이미 끝났다. 멈춰 서서 기다리는 코드는 없다. 사람의 답이 1초 뒤에 오든 내일 오든 thread_id만 알면 이어 간다.

# 2차 invoke: 같은 thread로, 입력 자리에 Command(resume=결정)을 넣는다. send_email이 이때 실행된다.
print("\n[4. 승인] Command(resume={'decisions': [{'type': 'approve'}]})")
resumed: dict[str, Any] = agent.invoke(Command(resume={"decisions": [{"type": "approve"}]}), thread_2)
show(resumed["messages"][len(paused["messages"]):])  # 재개한 뒤 새로 생긴 메시지만 본다
print("  next:", agent.get_state(thread_2).next, "| 보낸 메일:", len(SENT), "통 →", SENT[0]["to"])

# 6. 실행 3: 같은 요청을 새 thread에서 하고, 이번에는 거절한다.
thread_3: RunnableConfig = {"configurable": {"thread_id": "3"}}

print("\n[5. 거절] Command(resume={'decisions': [{'type': 'reject', 'message': ...}]})")
paused = agent.invoke({"messages": [HumanMessage(MAIL_REQUEST)]}, thread_3)
reject = {"type": "reject", "message": "사용자가 발송을 취소했다. 메일을 보내지 않았다."}
resumed = agent.invoke(Command(resume={"decisions": [reject]}), thread_3)
show(resumed["messages"][len(paused["messages"]):])
print("  보낸 메일:", len(SENT), "통")
print("\n[거절 뒤 모델의 답]", resumed["messages"][-1].text)
# [1. 그래프] create_agent가 돌려준 것은 LangGraph 그래프다.
#   노드: ['model', 'tools', 'HumanInTheLoopMiddleware.after_model']   ← 모델이 답한 직후(after_model)에 middleware가 끼어 있다
#
# [2. 조회만] 05번의 while 루프와 같은 순서로 메시지가 쌓인다.
#     (실행) get_student_count(1)
#     (실행) get_professors()
#     (실행) get_professor_email('김하늘')
#   human  text='1학년 학생 수와 1학년 담당 교수의 이메일 주소를 알려줘.'
#   ai     text='' tool_calls=['get_student_count', 'get_professors']
#   tool   text='32' name=get_student_count status=success
#   tool   text='[{"name": "김하늘", "grade": 1}, {"name": "이도윤"' name=get_professors status=success
#   ai     text='' tool_calls=['get_professor_email']
#   tool   text='haneul.kim@example.com' name=get_professor_email status=success
#   ai     text='1학년 학생 수는 32명입니다.\n\n1학년 담당 교수는 김하늘 교수이며, 이메일 ' tool_calls=[]
#   '__interrupt__' in result: False                    ← interrupt_on에 없는 Tool만 썼으므로 멈추지 않았다
#
# [3. 메일 요청] 조회 Tool은 그냥 실행되고, send_email 앞에서 멈춘다.
#     (실행) get_professors()
#     (실행) get_professor_email('김하늘')
#   human  text="1학년 담당 교수님께 '내일 오후 3시에 면담 가능하신가요?'라고 메일 보내줘."
#   ai     text='' tool_calls=['get_professors']
#   tool   text='[{"name": "김하늘", "grade": 1}, {"name": "이도윤"' name=get_professors status=success
#   ai     text='' tool_calls=['get_professor_email']
#   tool   text='haneul.kim@example.com' name=get_professor_email status=success
#   ai     text='' tool_calls=['send_email']               ← 마지막이 Tool을 요청한 AIMessage다. "(실행) send_email"은 아직 찍히지 않았다
#   승인 요청  name   : send_email
#              to     : haneul.kim@example.com
#              subject: 면담 가능 여부 문의                 ← 제목과 본문은 모델이 지었다. 사람이 확인해야 하는 까닭이다
#              body   : '김하늘 교수님, 안녕하세요.\n\n내일 오후 3시에 면담이 가능하실지 여쭤보고자 연락드립니다.' ...
#   next: ('HumanInTheLoopMiddleware.after_model',) | 보낸 메일: 0 통   ← middleware의 노드에서 멈춰 있다. tools 노드는 시작도 안 했다
#
# [4. 승인] Command(resume={'decisions': [{'type': 'approve'}]})
#     (실행) send_email(to='haneul.kim@example.com')      ← 이제야 실행된다. 한 번만 실행된다
#   tool   text='haneul.kim@example.com에게 메일을 보냈다.' name=send_email status=success
#   ai     text='1학년 담당 교수님은 김하늘 교수님 한 분이어서, 김하늘 교수님(haneul.k' tool_calls=[]
#   next: () | 보낸 메일: 1 통 → haneul.kim@example.com
#
# [5. 거절] Command(resume={'decisions': [{'type': 'reject', 'message': ...}]})
#     (실행) get_professors()
#     (실행) get_professor_email('김하늘')
#   tool   text='User rejected the tool call for `send_email`' name=send_email status=error
#                                                       ↑ 전체는 "User rejected the tool call for `send_email` with reason: 사용자가 발송을 취소했다. ..."다
#   ai     text='메일을 보내지 않았습니다. 발송 요청이 취소되어 김하늘 교수님께 메일이 전달되지' tool_calls=[]
#   보낸 메일: 1 통                                        ← 승인한 1통뿐이다. send_email은 실행되지 않았다
#
# [거절 뒤 모델의 답] 메일을 보내지 않았습니다. 발송 요청이 취소되어 김하늘 교수님께 메일이 전달되지 않았습니다. ...
#   ← 거절도 ToolMessage로 모델에게 가기 때문에 모델이 상황을 알고 사용자에게 설명한다. 제목·본문·답의 문장은 실행할 때마다 다르다

# 승인 대신 본문을 고쳐서 보내 보라. 4번의 resume 값을 아래로 바꾼다. 보낸편지함(SENT)의 body가 사람이 고친 글이 된다.
#   edited = {"name": action["name"], "args": {**action["args"], "body": "교수님, 내일 오후 3시에 면담 가능하신가요? - 1학년 홍길동"}}
#   Command(resume={"decisions": [{"type": "edit", "edited_action": edited}]})
#   모델에게는 "사람이 호출을 고쳐서 실행했다"는 ToolMessage가 가고, 모델이 그 사실을 사용자에게 알린다.
# create_agent에서 middleware 인자를 빼 보라. 노드가 ['model', 'tools'] 둘뿐이고, 3번에서 멈추지 않고 메일이 바로 나간다.
#   05번의 while 루프가 정확히 이 그래프다.
# checkpointer 인자를 빼 보라(invoke의 thread 인자도 함께). 3번은 멈추지만 4번에서
#   "Cannot use Command(resume=...) without checkpointer" RuntimeError가 난다. 멈춘 자리를 기억할 곳이 없기 때문이다.
# InMemorySaver를 SqliteSaver로 바꾸면(LangGraph 기초 18번) 3번까지 실행하고 프로그램을 끝내도 된다.
#   프로그램을 새로 실행해 같은 thread_id로 4번의 invoke만 하면 멈춘 자리에서 이어져 메일이 나간다.
#   "왜 while에 input()을 넣는 것으로는 부족한가"에서 말한 저장 → 종료 → 재개가 이것이다.
