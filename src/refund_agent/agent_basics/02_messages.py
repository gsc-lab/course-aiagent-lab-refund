"""Agent 기초 02: Messages — 모델에 보내는 메시지. 역할, 세 가지 표기, 대화 이어 가기.

01번과 달라진 점
  01번은 invoke에 문자열 하나를 넘겼다. 실제 대화는 역할이 다른 메시지 여러 개의 목록이다.
  메시지는 모델을 만들 때가 아니라 호출할 때 넣는다. init_chat_model은 설정만 받고, 대화는 invoke(목록)에 넘긴다.
  이 파일은 보내는 쪽을 다룬다. 글과 이미지를 함께 보내는 방법은 03번, 돌려받는 AIMessage의 속은 04번에서 본다.

메시지 클래스 네 가지 (langchain.messages)
  클래스          .type     OpenAI식 role   용도
  SystemMessage   system    system          모델에게 주는 지시. 역할·말투·규칙.
  HumanMessage    human     user            사용자의 말.
  AIMessage       ai        assistant       모델의 응답. invoke의 반환값이다.
  ToolMessage     tool      tool            Tool을 실행한 결과(뒤에서 다룬다).
  메시지 객체에는 role 속성이 없다. 역할은 .type이나 isinstance(msg, AIMessage)로 확인한다.
  역할 이름이 제조사 API의 user·assistant가 아니라 human·ai다.

입력으로 쓸 수 있는 세 가지 표기. 모두 같은 메시지 객체로 변환된다.
  객체  : HumanMessage("안녕")
  튜플  : ("human", "안녕")                        ("user", "안녕")도 된다
  dict  : {"role": "user", "content": "안녕"}      OpenAI식 표기
  문자열 하나 invoke("안녕")은 [HumanMessage("안녕")]의 줄임 표기다.
  이 폴더의 예제는 객체를 쓴다. 타입 검사가 되고, 응답으로 받은 AIMessage를 그대로 목록에 붙일 수 있기 때문이다.

제조사 형식으로는 chat model이 바꿔 보낸다
  제조사 API는 메시지 목록의 모양이 서로 다르다. 예를 들어 system을 두는 자리가 다르다.
  LangChain 메시지로 쓰면 이 차이를 신경 쓰지 않아도 된다. 호출할 때 chat model이 제조사 형식으로 바꾼다.

모델은 대화를 기억하지 않는다
  invoke는 매번 독립된 호출이다. 대화를 이어 가려면 지난 메시지를 모두 다시 보낸다.
  그래서 대화는 "메시지 목록에 계속 덧붙이는 것"이다. 04번 reducer(누적)와 같은 구조이고, 뒤에서 이 목록을 State에 넣는다.

실행: uv run python src/refund_agent/agent_basics/02_messages.py
"""
from dotenv import load_dotenv
from langchain.chat_models import init_chat_model
from langchain.messages import AIMessage, AnyMessage, HumanMessage, SystemMessage
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import convert_to_messages, convert_to_openai_messages

load_dotenv()

model: BaseChatModel = init_chat_model("anthropic:claude-haiku-5-5", max_tokens=1000)

# 1. 메시지를 만들고 역할을 확인한다.
messages: list[AnyMessage] = [SystemMessage("숫자만 답한다."), HumanMessage("2+3?")]
for msg in messages:
    print(type(msg).__name__, "| type:", msg.type, "| 내용:", msg.content)
# SystemMessage | type: system | 내용: 숫자만 답한다.
# HumanMessage | type: human | 내용: 2+3?

# 2. 세 가지 표기는 같은 객체가 된다. convert_to_messages는 invoke가 입력을 받을 때 내부에서 하는 변환이다.
as_tuples = [("system", "숫자만 답한다."), ("user", "2+3?")]
as_dicts = [{"role": "system", "content": "숫자만 답한다."}, {"role": "user", "content": "2+3?"}]
print("세 표기가 같은가:", convert_to_messages(as_tuples) == messages == convert_to_messages(as_dicts))
# 세 표기가 같은가: True

# 3. 같은 메시지가 제조사 형식으로 바뀐 모습. system을 두는 자리가 다르다.
#    _get_request_payload는 실제로 보낼 요청 본문을 만드는 내부 메서드다. 들여다보려고 쓴 것이고 평소에는 부르지 않는다.
print("OpenAI 형식   :", convert_to_openai_messages(messages))
print("Anthropic 요청:", model._get_request_payload(messages))  # type: ignore[attr-defined]
# OpenAI 형식   : [{'role': 'system', 'content': '숫자만 답한다.'}, {'role': 'user', 'content': '2+3?'}]
# Anthropic 요청: {'model': 'claude-haiku-5-5', 'max_tokens': 1000, 'messages': [{'role': 'user', 'content': '2+3?'}], 'system': '숫자만 답한다.'}
#   ← OpenAI는 system을 messages 안에 둔다. Anthropic은 messages 밖의 system 인자로 뺀다
#     llm.py가 messages.create(system=, messages=)로 직접 나눠 넣던 일을 chat model이 대신 한다

# 4. 호출: 메시지 목록을 넘기고 AIMessage를 받는다.
reply: AIMessage = model.invoke(messages)
print(type(reply).__name__, "| type:", reply.type, "| 내용:", reply.text)
# AIMessage | type: ai | 내용: 5

# 5. 대화 이어 가기: 받은 AIMessage와 새 질문을 목록에 붙여 전체를 다시 보낸다.
history: list[AnyMessage] = [
    SystemMessage("한 문장으로 짧게 답한다."),
    HumanMessage("내 주문 번호는 ORD-1001이야."),
]
first: AIMessage = model.invoke(history)
print("[1회차]", first.text)

history += [first, HumanMessage("내 주문 번호가 뭐였지?")]
second: AIMessage = model.invoke(history)
print("[2회차]", second.text)
print("보낸 메시지:", [m.type for m in history])

# 지난 대화를 빼고 질문만 보내면 모델은 주문 번호를 알지 못한다. 기억은 모델이 아니라 메시지 목록에 있다.
alone: AIMessage = model.invoke([SystemMessage("한 문장으로 짧게 답한다."), HumanMessage("내 주문 번호가 뭐였지?")])
print("[기록 없이]", alone.text)
# [1회차] 알려주신 주문 번호는 ORD-1001이네요. 다만 저는 주문 시스템에 접근할 수 없어서 배송 상태나 주문 내역은 직접 확인해 드릴 수 없습니다.
# [2회차] 방금 말씀하신 주문 번호는 ORD-1001입니다.
# 보낸 메시지: ['system', 'human', 'ai', 'human']
# [기록 없이] 죄송하지만 저는 대화 내역이나 개인 주문 정보에 접근할 수 없어서 주문 번호를 알 수 없습니다.
#   ← 문장은 실행할 때마다 다르다

# first.usage_metadata와 second.usage_metadata를 출력해 보라. 지난 메시지를 다시 보내므로 input_tokens가 회차마다 늘어난다.
# history에 first를 붙이지 않고 질문만 붙여 보라. HumanMessage가 연달아 두 개지만 오류 없이 user 메시지 하나로 합쳐 보낸다.
#   모델은 자기가 1회차에 무슨 답을 했는지 모르는 채로 답한다.
# SystemMessage를 HumanMessage 두 개 사이에 넣고 _get_request_payload로 확인해 보라. 경고와 함께 system 인자로 옮겨진다.
# model.invoke([SystemMessage("숫자만 답한다.")])를 실행해 보라. 사용자 메시지가 없어 Anthropic이 400 오류로 거부한다.
