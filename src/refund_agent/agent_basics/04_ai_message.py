"""Agent 기초 04: AIMessage — 모델이 돌려준 응답의 속. content, text, content_blocks, thinking.

03번과 달라진 점
  02·03번은 보내는 메시지를 다뤘고 응답은 .text만 읽었다. 이 파일은 돌려받은 AIMessage를 열어 본다.
  03번에서 본 블록이 응답에도 그대로 쓰인다. 보낼 때는 글·이미지 블록이었고, 받을 때는 글·추론 블록이다.

본문을 읽는 세 가지 속성
  content        : 제조사가 준 원본. 문자열일 때도 있고 블록의 목록일 때도 있다. 실행마다 타입이 바뀔 수 있다.
  text           : content가 어떤 모양이든 답 글자만 이어 붙인 문자열. 답을 읽을 때는 이것을 쓴다.
  content_blocks : content를 제조사와 무관한 표준 블록의 목록으로 바꾼 것. 블록별로 다룰 때 쓴다.

thinking(추론)
  모델이 답을 쓰기 전에 하는 내부 추론이다. 할지 말지는 모델이 질문마다 정한다(adaptive).
  추론을 하면 응답에 추론 블록이 하나 더 들어오고, content가 문자열에서 블록 목록으로 바뀐다.
  추론 블록의 signature는 난수가 아니다. 추론을 암호화해 서명한 값이다.
    이 응답을 다음 요청에 다시 보낼 때 서버가 원본인지 확인하는 데 쓴다. 지우거나 고치지 않는다.
  기본 설정은 추론 내용을 돌려주지 않아 추론 블록의 글이 비어 있다. 요약을 받으려면 display를 지정한다.
  thinking과 effort는 Anthropic 전용 인자다(01번의 "전용 이름"). OpenAI 모델에는 reasoning_effort 등을 쓴다.

max_tokens는 추론과 답을 합친 상한이다
  추론에 토큰을 많이 쓰면 답에 쓸 몫이 줄어, 답이 중간에 끊기거나 아예 빈다. 예외는 나지 않는다.
  끊겼는지는 종료 이유로 확인한다. 추론하는 모델에는 상한을 넉넉하게 준다.

그 밖에 들어 있는 것
  usage_metadata    : 토큰 사용량. 키 이름이 제조사와 무관하게 같다. 추론에 쓴 토큰도 따로 나온다.
  response_metadata : 제조사가 준 나머지 정보. 종료 이유(finish_reason), 모델 이름 등.
  tool_calls        : 모델이 요청한 Tool 호출 목록. 지금은 []다(05번).

실행: uv run python src/refund_agent/agent_basics/04_ai_message.py
"""
from dotenv import load_dotenv
from langchain.chat_models import init_chat_model
from langchain.messages import AIMessage, AnyMessage, HumanMessage, SystemMessage
from langchain_core.language_models import BaseChatModel

load_dotenv()

MODEL = "anthropic:claude-haiku-5-5"
messages: list[AnyMessage] = [
    SystemMessage("한 문장으로 짧게 답한다."),
    HumanMessage("환불 수수료는 결제액의 10%이고 최소 3,000원이다. 25,000원과 48,000원 주문을 각각 환불하면 수수료 합계는?"),
]


def show(reply: AIMessage) -> None:
    """AIMessage의 본문을 세 가지 속성으로 본다. 긴 값은 앞부분만 출력한다."""
    print("  content 타입  :", type(reply.content).__name__)
    print("  text          :", reply.text)
    for block in reply.content_blocks:
        summary = {key: str(value)[:40] for key, value in block.items()}
        print("  content_block :", summary)


# 1. 추론을 끈 응답. content가 문자열이고, 블록은 text 하나다.
plain: BaseChatModel = init_chat_model(MODEL, max_tokens=3000, thinking={"type": "disabled"})
reply: AIMessage = plain.invoke(messages)
print("[추론 끔]")
show(reply)

# 2. 추론을 한 응답. content가 블록 목록이 되고, 추론 블록이 앞에 붙는다. text는 여전히 답만 준다.
#    effort="high"는 추론을 더 하게 한다. display="summarized"는 추론 내용을 요약해 돌려받는다.
thinker: BaseChatModel = init_chat_model(
    MODEL, max_tokens=3000, thinking={"type": "adaptive", "display": "summarized"}, effort="high"
)
thought: AIMessage = thinker.invoke(messages)
print("[추론 함]")
show(thought)

# 3. 토큰 사용량과 종료 이유. 추론에 쓴 토큰은 output_tokens에 포함된다.
usage = thought.usage_metadata or {}
print("출력 토큰:", usage.get("output_tokens"), "| 그중 추론:", usage.get("output_token_details", {}).get("reasoning"))
print("종료 이유:", thought.response_metadata.get("finish_reason"), "| tool_calls:", thought.tool_calls)

# 4. 추론이 든 AIMessage도 통째로 목록에 붙여 대화를 이어 간다. 서명은 손대지 않고 그대로 돌려보낸다.
follow_up: AIMessage = thinker.invoke([*messages, thought, HumanMessage("둘 중 수수료가 더 큰 주문은?")])
print("[이어서]", follow_up.text)

# 5. max_tokens가 모자라면 예외 없이 답이 끊긴다. 종료 이유가 max_tokens로 바뀐다.
short: BaseChatModel = init_chat_model(MODEL, max_tokens=15, thinking={"type": "disabled"})
cut: AIMessage = short.invoke(messages)
print("[상한 15]", repr(cut.text), "| 종료 이유:", cut.response_metadata.get("finish_reason"))
# [추론 끔]
#   content 타입  : str
#   text          : 25,000원 주문: 10% = 2,500원 → 최소 3,000원 적용 → 3,000원 ... 수수료 합계: 3,000 + 4,800 = **7,800원**
#   content_block : {'type': 'text', 'text': '25,000원 주문: 10% = 2,500원 → 최소 3,000원 적용 '}
# [추론 함]
#   content 타입  : list
#   text          : 25,000원 주문은 10%가 2,500원이라 최소 금액 3,000원이 적용되고, 48,000원 주문은 4,800원이므로 수수료 합계는 7,800원이다.
#   content_block : {'type': 'reasoning', 'reasoning': "I'm working out the two amounts: 10% of ", 'extras': "{'signature': 'CAQSlwYKEAgUGAI4AUIIdGhpb"}
#   content_block : {'type': 'text', 'text': '25,000원 주문은 10%가 2,500원이라 최소 금액 3,000원이 '}
# 출력 토큰: 149 | 그중 추론: 77
# 종료 이유: end_turn | tool_calls: []
# [이어서] 48,000원 주문이 수수료 4,800원으로 25,000원 주문의 3,000원보다 더 크다.
# [상한 15] '25,000원 주문: 10% = 2,' | 종료 이유: max_tokens
#   ← 문장과 토큰 수는 실행할 때마다 다르다
#   ← 같은 질문인데 content의 타입이 str과 list로 갈렸다. text는 두 경우 모두 답만 준다
#   ← 출력 토큰의 절반가량이 추론이다. 이만큼이 max_tokens에서 먼저 빠진다

# print(thought.content)를 실행해 보라. Anthropic 원본 블록({'type': 'thinking', 'signature': ...})이 그대로 보인다.
#   content_blocks는 같은 블록을 표준 이름(reasoning)으로 바꿔 준 것이다.
# thinker에서 display를 빼 보라. 추론 블록의 글이 빈 문자열이 되고 signature만 남는다.
# thinker에서 effort를 빼고 여러 번 실행해 보라. 추론을 할 때도 안 할 때도 있어 content 타입이 실행마다 달라진다.
# thinker의 max_tokens를 60으로 줄여 보라. 추론이 상한을 다 써서 text가 빈 문자열이 된다. 오류는 나지 않는다.
# thought.content[0]["signature"]의 글자를 바꾼 뒤 4번을 실행해 보라. Anthropic이 Invalid signature 400 오류로 거부한다.
