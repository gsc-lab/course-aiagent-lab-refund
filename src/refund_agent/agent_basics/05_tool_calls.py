"""Agent 기초 05: Tool 호출 — 모델이 Tool을 요청하고, 우리가 실행해 결과를 돌려주고, 모델이 최종 답을 쓰는 한 바퀴.

04번과 달라진 점
  04번까지 모델은 글로만 답했다. 이 파일은 모델에게 Tool(파이썬 함수)을 알려 주고, 모델이 그것을 쓰게 한다.
  모델은 함수를 직접 실행하지 못한다. "이 함수를 이 인자로 불러 달라"는 요청(tool_calls)을 AIMessage에 담아 돌려줄 뿐이다.
  실행은 우리 코드가 하고, 결과를 ToolMessage로 만들어 다음 요청에 붙인다. 그제야 모델이 결과를 보고 답을 쓴다.

한 바퀴의 절차 (이 파일의 1~4단계)
  1) 준비  : @tool로 함수를 Tool로 만들고, bind_tools로 모델에 Tool 목록(이름·설명·인자 스키마)을 알려 준다.
  2) 요청  : HumanMessage를 보내면 AIMessage가 온다. 답 대신 tool_calls가 차 있고 종료 이유가 tool_use다.
  3) 실행  : tool_calls의 각 항목을 Tool에 넘겨 실행한다. 결과는 ToolMessage다. tool_call_id로 어느 요청의 답인지 잇는다.
  4) 답    : [질문, AIMessage, ToolMessage...]를 통째로 다시 보낸다. 결과를 반영한 최종 AIMessage가 오고 tool_calls는 []다.
  모델이 또 tool_calls를 내면 3~4를 반복한다. 이 반복이 Agent 루프다. Tool 호출만 반복한다면 while 하나로 충분하다.

이 파일의 질문: 1학년 학생 수와 1학년 담당 교수의 이메일 주소. 두 바퀴가 돈다.
  첫 바퀴  : get_student_count와 get_professors. 서로 독립이라 모델이 한 응답에 함께 요청한다(병렬 호출).
  둘째 바퀴: get_professor_email. 인자인 교수 이름이 get_professors 결과에 있어서, 그 결과를 받은 뒤에야 요청할 수 있다(연쇄 호출).

메시지 구조
  AIMessage.tool_calls : [{"name": Tool 이름, "args": {인자}, "id": 호출 id, "type": "tool_call"}, ...]
    제조사와 무관한 형식이다. 원본은 content의 tool_use 블록에 있고, content_blocks에서는 tool_call 블록이다.
    리스트인 까닭은 한 응답에 여러 호출이 들어올 수 있어서다. 서로 독립인 호출은 모델이 한 번에 요청한다.
  ToolMessage : content(결과를 글로), tool_call_id(짝이 되는 호출 id), name(Tool 이름), status("success"/"error")
    Tool.invoke(호출 항목)처럼 tool_calls의 항목을 통째로 넘기면 id·name이 채워진 ToolMessage를 바로 돌려준다.
  요청으로 보낼 때 AIMessage의 tool_calls는 Anthropic의 tool_use 블록으로, ToolMessage는 user 역할의 tool_result 블록으로 바뀐다.
    AIMessage와 ToolMessage는 짝이다. AIMessage 바로 뒤에 그 호출 전부의 ToolMessage가 와야 한다. 하나라도 빠지면 400 오류다.

왜 필요한가
  runtime.py의 Tool 호출 루프(tool_use → 실행 → tool_result)가 이 한 바퀴다. 그쪽은 Anthropic SDK 형식을 직접 다루고,
  여기서는 LangChain이 tool_calls·ToolMessage로 제조사 형식을 감싼다.

실행: uv run python src/refund_agent/agent_basics/05_tool_calls.py
"""
import json
from typing import Any

from dotenv import load_dotenv
from langchain.chat_models import init_chat_model
from langchain.messages import AIMessage, AnyMessage, HumanMessage, ToolMessage
from langchain.tools import BaseTool, tool
from langchain_core.language_models import BaseChatModel
from langchain_core.runnables import Runnable

load_dotenv()

MODEL = "anthropic:claude-haiku-5-5"

# 가짜 학과 DB. 이름과 주소는 지어낸 것이다.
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


# 1. 준비: @tool이 함수를 Tool로 만든다. 함수 이름이 Tool 이름, docstring이 설명, 인자의 타입 힌트가 인자 스키마가 된다.
#    모델은 이 세 가지만 보고 언제 무엇을 넣어 부를지 정한다. docstring은 모델에게 쓰는 설명이다.
#    반환형(-> int 등)은 모델에게 가지 않는다. 결과의 모양을 모델이 미리 알아야 하면 docstring에 적는다(get_professors).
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


tools: list[BaseTool] = [get_student_count, get_professors, get_professor_email]
by_name: dict[str, BaseTool] = {t.name: t for t in tools}

print("[1. Tool 스키마] 모델에게 전달되는 것은 이 세 가지다.")
for t in tools:
    print(f"  name={t.name!r} description={t.description!r} args={t.args}")

# bind_tools: 요청마다 Tool 목록을 함께 보내는 모델을 만든다. 모델 자체는 그대로고, 요청에 tools 항목이 추가된다.
model: BaseChatModel = init_chat_model(MODEL, max_tokens=1000)
model_with_tools: Runnable[Any, AIMessage] = model.bind_tools(tools)


def show(label: str, msg: AnyMessage) -> None:
    """메시지 하나를 한 줄 요약으로 본다."""
    extra = ""
    if isinstance(msg, AIMessage):
        calls = [(c["name"], c["args"]) for c in msg.tool_calls]
        extra = f" tool_calls={calls} finish={msg.response_metadata.get('finish_reason')}"
    elif isinstance(msg, ToolMessage):
        extra = f" name={msg.name} status={msg.status} tool_call_id={msg.tool_call_id[:12]}..."
    print(f"  {label:<12} {msg.type:<6} text={msg.text[:40]!r}{extra}")


# 2. 요청: 모델이 답 대신 Tool 호출을 요청한다. 학생 수와 교수 목록은 서로 독립이라 호출 두 개가 한 응답에 들어온다.
messages: list[AnyMessage] = [HumanMessage("1학년 학생 수와 1학년 담당 교수의 이메일 주소를 알려줘.")]
reply: AIMessage = model_with_tools.invoke(messages)
messages.append(reply)

print("\n[2. 첫 응답] 답이 아니라 호출 요청이다.")
show("AIMessage", reply)
print("  content_blocks:", [b["type"] for b in reply.content_blocks])
print("  tool_calls    :", json.dumps(reply.tool_calls, ensure_ascii=False))

# 3. 실행: 호출 항목을 Tool에 통째로 넘기면 ToolMessage가 돌아온다. 결과·id·이름이 채워져 있다.
#    호출이 두 개면 ToolMessage도 두 개다. 둘 다 messages에 붙여야 다음 요청이 받아들여진다.
print("\n[3. Tool 실행]")
for call in reply.tool_calls:
    result: ToolMessage = by_name[call["name"]].invoke(call)
    show("ToolMessage", result)
    messages.append(result)

# 4. 답: 지금까지의 메시지를 통째로 보낸다. 모델이 결과를 보고 다음 호출을 요청하거나 최종 답을 쓴다.
#    get_professor_email의 인자는 get_professors 결과에 든 이름이다. 그래서 첫 응답에서 함께 요청하지 못했고, 여기서 한 바퀴가 더 돈다.
print("\n[4. 다시 요청] tool_calls가 빌 때까지 3~4를 반복한다.")
while True:
    reply = model_with_tools.invoke(messages)
    messages.append(reply)
    show("AIMessage", reply)
    if not reply.tool_calls:
        break
    for call in reply.tool_calls:
        result = by_name[call["name"]].invoke(call)
        show("ToolMessage", result)
        messages.append(result)

print("\n[최종 답]", reply.text)

# 5. 전체 대화의 모양. human → ai(호출 2개) → tool 2개 → ai(호출 1개) → tool → ai(답) 순으로 쌓인다.
print("\n[5. 대화 전체]")
for i, m in enumerate(messages):
    show(f"messages[{i}]", m)

# 6. 실제 요청(Anthropic 형식)에서는 어떻게 보이는가. tool_calls는 tool_use 블록, ToolMessage는 user 역할의 tool_result 블록이다.
#    bind_tools가 붙여 둔 인자(tools)는 model_with_tools.kwargs에 있다. 실제 요청은 모델이 이 둘을 합쳐 만든다.
payload = model._get_request_payload(messages, **model_with_tools.kwargs)  # type: ignore[attr-defined]
print("\n[6. Anthropic 요청 형식]")
print("  tools[0] :", json.dumps(payload["tools"][0], ensure_ascii=False)[:120], "...")
for m in payload["messages"][:3]:
    blocks = m["content"] if isinstance(m["content"], list) else [{"type": "text"}]
    print(f"  role={m['role']:<9} blocks={[b['type'] for b in blocks]}")
# [1. Tool 스키마] 모델에게 전달되는 것은 이 세 가지다.
#   name='get_student_count' description='학년을 받아 그 학년의 학생 수를 조회한다.' args={'grade': {'title': 'Grade', 'type': 'integer'}}
#   name='get_professors' description='학과 교수 목록을 조회한다. 각 항목은 name(교수 이름)과 grade(담당 학년)이다.' args={}
#   name='get_professor_email' description='교수 이름으로 그 교수의 이메일 주소를 조회한다.' args={'name': {'title': 'Name', 'type': 'string'}}
#                                                       ↑ 반환형은 어디에도 없다. 인자가 없는 Tool은 args가 {}다
# [2. 첫 응답] 답이 아니라 호출 요청이다.
#   AIMessage    ai     text='' tool_calls=[('get_student_count', {'grade': 1}), ('get_professors', {})] finish=tool_use
#   content_blocks: ['reasoning', 'tool_call', 'tool_call']   ← 호출이 두 개다. 추론 블록이 붙을 때도 있다(04번). text는 빈 문자열이다
#   tool_calls    : [{"name": "get_student_count", "args": {"grade": 1}, "id": "toolu_011UAY...", "type": "tool_call"},
#                    {"name": "get_professors", "args": {}, "id": "toolu_01Hzeg...", "type": "tool_call"}]
#                                                       ↑ 호출마다 id가 다르다. 결과를 이 id로 짝짓는다
# [3. Tool 실행]
#     (실행) get_student_count(1)
#   ToolMessage  tool   text='32' name=get_student_count status=success tool_call_id=toolu_011UAY...
#     (실행) get_professors()
#   ToolMessage  tool   text='[{"name": "김하늘", "grade": 1}, {"name": "' name=get_professors status=success tool_call_id=toolu_01Hzeg...
#                                                       ↑ int도 list도 JSON 문자열이 됐다. 모델에게는 글로 간다
# [4. 다시 요청] tool_calls가 빌 때까지 3~4를 반복한다.
#   AIMessage    ai     text='' tool_calls=[('get_professor_email', {'name': '김하늘'})] finish=tool_use
#     (실행) get_professor_email('김하늘')                ← 모델이 교수 목록에서 1학년 담당의 이름을 골라 인자로 넣었다
#   ToolMessage  tool   text='haneul.kim@example.com' name=get_professor_email status=success tool_call_id=toolu_01N7ZR...
#   AIMessage    ai     text='1학년 학생 수는 32명입니다.\n\n1학년 담당 교수는 김하늘 교수이며, ' tool_calls=[] finish=end_turn
#
# [최종 답] 1학년 학생 수는 32명입니다.
# 1학년 담당 교수는 김하늘 교수이며, 이메일 주소는 haneul.kim@example.com입니다.
#
# [5. 대화 전체]
#   messages[0]  human  text='1학년 학생 수와 1학년 담당 교수의 이메일 주소를 알려줘.'
#   messages[1]  ai     text='' tool_calls=[('get_student_count', {'grade': 1}), ('get_professors', {})] finish=tool_use
#   messages[2]  tool   text='32' name=get_student_count status=success tool_call_id=toolu_011UAY...
#   messages[3]  tool   text='[{"name": "김하늘", "grade": 1}, {"name": "' name=get_professors status=success tool_call_id=toolu_01Hzeg...
#   messages[4]  ai     text='' tool_calls=[('get_professor_email', {'name': '김하늘'})] finish=tool_use
#   messages[5]  tool   text='haneul.kim@example.com' name=get_professor_email status=success tool_call_id=toolu_01N7ZR...
#   messages[6]  ai     text='1학년 학생 수는 32명입니다.\n\n1학년 담당 교수는 김하늘 교수이며, ' tool_calls=[] finish=end_turn
#                                                       ↑ Tool은 세 번 실행됐지만 Tool을 요청한 응답은 두 번이다. 병렬 호출이 바퀴 수를 줄인다
# [6. Anthropic 요청 형식]
#   tools[0] : {"name": "get_student_count", "input_schema": {"properties": {"grade": {"type": "integer"}}, "required": ["grade"], ...
#   role=user      blocks=['text']
#   role=assistant blocks=['thinking', 'tool_use', 'tool_use']   ← AIMessage. tool_calls 두 개가 tool_use 블록 두 개가 됐다
#   role=user      blocks=['tool_result', 'tool_result']         ← ToolMessage 두 개가 user 메시지 하나로 합쳐졌다. Anthropic에는 tool 역할이 없다
#   ← 호출 id(toolu_...)와 문장은 실행할 때마다 다르다. 모델이 호출을 나누는 방식이 달라져 바퀴 수가 바뀌기도 한다

# 질문을 "2학년 학생 수는?"으로 바꿔 보라. get_student_count 하나만 부르고 한 바퀴로 끝난다.
#   bind_tools는 Tool을 알려 줄 뿐이다. 어느 Tool을 몇 번 부를지는 모델이 질문을 보고 정한다.
# 3단계에서 ToolMessage 두 개 중 하나만 messages에 붙이고 4단계를 실행해 보라. tool_use에 짝이 없다는 400 오류가 난다.
# get_professors의 docstring을 지워 보라. @tool이 설명 없는 함수는 받지 않아 ValueError가 난다. 설명은 모델이 읽는 필수 정보다.
# 질문을 "4학년 학생 수는?"으로 바꿔 보라. get_student_count에서 KeyError(4)가 그대로 올라와 프로그램이 멈춘다.
#   Tool 실행을 try/except로 감싸 오류를 ToolMessage로 돌려주면 멈추지 않는다. 모델이 오류를 읽고 "조회하지 못했다"고 답한다.
#     try:
#         result = by_name[call["name"]].invoke(call)
#     except Exception as exc:
#         result = ToolMessage(f"오류: {exc!r}", tool_call_id=call["id"], name=call["name"], status="error")
