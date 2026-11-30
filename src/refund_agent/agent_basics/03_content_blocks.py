"""Agent 기초 03: Content blocks — 메시지 하나에 글과 이미지를 함께 담는다.

02번과 달라진 점
  02번의 메시지는 내용이 문자열 하나였다. 메시지의 내용은 여러 조각(블록)의 목록일 수도 있다.
  글과 이미지를 함께 보내려면 블록 목록으로 쓴다. 메시지를 여러 개 보내는 것이 아니라 메시지 하나의 속이 여러 조각이다.

content_blocks
  블록은 {"type": ..., ...} 모양의 dict다. type이 블록의 종류를 정한다.
    {"type": "text", "text": "글"}
    {"type": "image", "url": "https://..."}                                인터넷에 공개된 이미지
    {"type": "image", "base64": "...", "mime_type": "image/jpeg"}          내 컴퓨터의 파일
  HumanMessage(content_blocks=[...])로 만든다. 블록의 모양은 제조사와 무관한 LangChain 표준이다.
  문자열 메시지도 블록으로 볼 수 있다. HumanMessage("안녕")은 text 블록 하나짜리 메시지다.

url과 base64의 차이
  url    : 제조사 서버가 그 주소에서 직접 내려받는다. 서버가 열 수 없는 주소(없는 파일, 로그인 필요)면 400 오류가 난다.
  base64 : 파일 내용을 글자로 바꿔 요청에 실어 보낸다. 로컬 파일은 이 방법을 쓴다. 요청 본문이 그만큼 커진다.

이미지도 입력 토큰을 쓴다
  이미지 한 장이 글 수천 자만큼의 토큰을 쓴다. 02번에서 봤듯 대화를 이어 가면 지난 메시지를 다시 보내므로,
    이미지가 든 메시지는 회차마다 그 비용을 다시 낸다.

실행: uv run python src/refund_agent/agent_basics/03_content_blocks.py
"""
import base64
import urllib.request

from dotenv import load_dotenv
from langchain.chat_models import init_chat_model
from langchain.messages import AIMessage, HumanMessage
from langchain_core.language_models import BaseChatModel

load_dotenv()

model: BaseChatModel = init_chat_model("anthropic:claude-haiku-5-5", max_tokens=1000)

# Wikimedia Commons에 공개된 사진. 고양이 한 장, 개 한 장.
CAT_URL = "https://upload.wikimedia.org/wikipedia/commons/3/3a/Cat03.jpg"
DOG_URL = "https://upload.wikimedia.org/wikipedia/commons/2/26/YellowLabradorLooking_new.jpg"

# 1. 문자열 메시지도 블록으로 볼 수 있다.
plain = HumanMessage("안녕")
print("content       :", repr(plain.content))
print("content_blocks:", plain.content_blocks)
# content       : '안녕'
# content_blocks: [{'type': 'text', 'text': '안녕'}]

# 2. 글 하나와 이미지 둘을 메시지 하나에 담아 보낸다. invoke에는 메시지가 하나여도 목록으로 넘긴다.
question = HumanMessage(
    content_blocks=[
        {"type": "text", "text": "두 사진에 있는 동물을 각각 한 단어로 답해 줘."},
        {"type": "image", "url": CAT_URL},
        {"type": "image", "url": DOG_URL},
    ]
)
reply: AIMessage = model.invoke([question])
print("[url]", reply.text)
print("입력 토큰:", (reply.usage_metadata or {}).get("input_tokens"))
# [url] 첫 번째 사진: 고양이
# 두 번째 사진: 개
# 입력 토큰: 3931          ← 같은 질문을 글로만 보내면 36이다. 나머지는 이미지 두 장의 몫이다

# 3. 제조사 형식으로 바뀐 모습. 표준 블록이 Anthropic의 이미지 블록 모양으로 바뀐다.
payload = model._get_request_payload([question])  # type: ignore[attr-defined]
print("Anthropic 요청:", payload["messages"][0]["content"][1])
# Anthropic 요청: {'type': 'image', 'source': {'type': 'url', 'url': 'https://upload.wikimedia.org/wikipedia/commons/3/3a/Cat03.jpg'}}
#   ← {"type": "image", "url": ...}이 Anthropic이 요구하는 source 구조로 바뀌었다. OpenAI 모델이면 OpenAI 구조로 바뀐다

# 4. base64로 보낸다. 로컬 파일이라면 open("photo.jpg", "rb").read()로 읽은 바이트를 쓴다.
#    여기서는 파일 대신 같은 사진을 내려받아 바이트를 얻는다.
request = urllib.request.Request(CAT_URL, headers={"User-Agent": "Mozilla/5.0"})
image_bytes: bytes = urllib.request.urlopen(request, timeout=30).read()
encoded: str = base64.b64encode(image_bytes).decode()
print("파일 크기:", len(image_bytes), "바이트 → base64 글자 수:", len(encoded))

from_file = HumanMessage(
    content_blocks=[
        {"type": "text", "text": "사진에 있는 동물을 한 단어로 답해 줘."},
        {"type": "image", "base64": encoded, "mime_type": "image/jpeg"},
    ]
)
reply = model.invoke([from_file])
print("[base64]", reply.text)
# 파일 크기: 279603 바이트 → base64 글자 수: 372804
# [base64] 고양이
#   ← 답은 url로 보낼 때와 같다. 요청에 실어 보낸 글자 수만 37만 자로 늘었다

# 이미지 주소를 "https://example.com/photo1.jpg"처럼 없는 주소로 바꿔 보라. Anthropic이 Unable to download 400 오류로 거부한다.
# 2번의 invoke([question])에서 대괄호를 빼 보라. 메시지 하나를 그대로 넘기면 ValueError가 난다. 입력은 문자열이거나 목록이다.
# 2번에서 text 블록을 빼고 이미지만 보내 보라. 오류 없이 모델이 사진을 알아서 설명한다.
# print(question.text)를 실행해 보라. 이미지 블록은 건너뛰고 글만 나온다. 04번의 AIMessage.text와 같은 동작이다.
