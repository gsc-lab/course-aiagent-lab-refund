"""Agent 기초 01: Chat model — LangChain으로 LLM을 호출한다. 제조사별 클래스와 init_chat_model.

왜 LangChain을 거치는가
  llm.py는 Anthropic SDK를 직접 부른다. 요청과 응답이 Anthropic 전용이라, 제조사를 바꾸면 호출부를 다시 써야 한다.
  LangChain은 제조사별 SDK를 같은 모양의 "chat model"로 감싼다. 어느 제조사든 model.invoke(메시지) → AIMessage다.
  이 파일은 OpenAI와 Claude를 두 가지 방법으로 만들어, 넷 모두 같은 코드로 호출되는 것을 확인한다.
  chat model도 그래프와 같은 Runnable이라 invoke·ainvoke·stream(12·13번)을 그대로 쓴다. 메시지 형식은 02번에서 다룬다.

LangChain이 제공하는 네 단계. 각 단계는 바로 앞 단계를 감싼다.
  1) 제조사별 클래스  ChatOpenAI, ChatAnthropic ...
       제조사 SDK를 감싼 chat model. LLM을 한 번 호출한다.
  2) init_chat_model("제조사:모델")
       문자열을 보고 1)의 클래스를 골라 만드는 함수. 새로운 종류의 모델이 아니다.
  3) create_agent(model, tools)                    → 이 폴더 뒤쪽에서 다룬다
       "LLM 호출 → Tool 실행 → 다시 LLM 호출"을 끝날 때까지 반복한다.
  4) create_deep_agent(...)                        → 소개만 한다
       3)에 계획 세우기, 파일 읽고 쓰기, 하위 Agent를 더했다.

언제 무엇을 쓰는가
  init_chat_model : 기본 선택. 모델이 문자열이라 설정만 바꿔 제조사를 교체할 수 있다.
  제조사별 클래스 : 그 제조사에만 있는 기능을 쓰거나, 제조사를 바꿀 일이 없을 때.
  create_agent    : 모델이 Tool을 골라 쓰게 할 때.
  deep agent      : 스스로 계획하며 오래 실행하는 작업(조사·코딩). 단순한 Tool 호출에는 과하다.
  제조사 SDK 직접 : LangChain이 아직 지원하지 않는 기능이 필요할 때.

인자 이름
  init_chat_model에 넘긴 인자는 제조사 SDK가 아니라 1)의 클래스 생성자로 전달된다.
  공통 이름 : temperature, max_tokens, timeout, max_retries, stop, api_key, base_url. 제조사가 달라도 같다.
  전용 이름 : thinking(Anthropic), seed(OpenAI)처럼 한 제조사 클래스에만 있다. 쓰면 코드가 그 제조사에 묶인다.

필요한 패키지
  langchain               init_chat_model, create_agent
  langchain-openai        ChatOpenAI
  langchain-anthropic     ChatAnthropic
  langchain-google-genai  ChatGoogleGenerativeAI
  deepagents              create_deep_agent
  langchain에는 제조사 클래스가 없다. 쓸 제조사의 패키지를 따로 설치한다. init_chat_model을 써도 마찬가지다.
  제조사 SDK(openai, anthropic ...)는 제조사 패키지를 설치할 때 함께 들어온다.
  이 프로젝트에는 langchain, langchain-openai, langchain-anthropic이 들어 있다.

API 키: 환경 변수 OPENAI_API_KEY와 ANTHROPIC_API_KEY. load_dotenv()가 프로젝트 루트의 .env에서 읽어 온다.

실행: uv run python src/refund_agent/agent_basics/01_chat_model.py
"""
from dotenv import load_dotenv
from langchain.chat_models import init_chat_model
from langchain.messages import AIMessage
from langchain_anthropic import ChatAnthropic
from langchain_core.language_models import BaseChatModel
from langchain_openai import ChatOpenAI

load_dotenv()

# 실습용이므로 빠르고 저렴한 모델을 쓴다.
OPENAI_MODEL = "gpt-6.2-sol"
CLAUDE_MODEL = "claude-haiku-5-5"

# 1. 제조사별 클래스로 만든다. 클래스가 제조사마다 다르지만 인자 이름(model, max_tokens)은 같다.
#    pyright 예외: 타입 검사기는 별칭(max_completion_tokens, model_name 등)만 생성자 인자로 인정한다.
#    실행은 공통 이름으로도 되므로, 읽기 쉬운 공통 이름을 쓰고 이 두 줄만 검사를 끈다.
openai_by_class: ChatOpenAI = ChatOpenAI(model=OPENAI_MODEL, max_tokens=300)  # pyright: ignore[reportCallIssue]
claude_by_class: ChatAnthropic = ChatAnthropic(model=CLAUDE_MODEL, max_tokens=300)  # pyright: ignore[reportCallIssue]

# 2. init_chat_model로 만든다. "제조사:모델"에서 제조사를 읽어 클래스를 고르고, 나머지 인자는 그 생성자에 넘긴다.
openai_by_init: BaseChatModel = init_chat_model(f"openai:{OPENAI_MODEL}", max_tokens=300)
claude_by_init: BaseChatModel = init_chat_model(f"anthropic:{CLAUDE_MODEL}", max_tokens=300)

print("openai:...    →", type(openai_by_init).__name__, "| ChatOpenAI인가:", type(openai_by_init) is ChatOpenAI)
print("anthropic:... →", type(claude_by_init).__name__, "| ChatAnthropic인가:", type(claude_by_init) is ChatAnthropic)
# openai:...    → ChatOpenAI | ChatOpenAI인가: True
# anthropic:... → ChatAnthropic | ChatAnthropic인가: True
#   ← 같은 함수가 문자열에 따라 다른 클래스를 만든다. init_chat_model은 1)의 클래스를 골라 줄 뿐이다

# 3. 호출 방법은 넷이 같다. invoke(메시지)로 부르고 AIMessage를 받는다. 문자열은 사용자 메시지 하나로 취급한다.
question = "오늘은 무슨 요일? 한 문장으로 답해 줘."

models: dict[str, BaseChatModel] = {
    "ChatOpenAI": openai_by_class,
    "ChatAnthropic": claude_by_class,
    "init(openai)": openai_by_init,
    "init(anthropic)": claude_by_init,
}
for label, model in models.items():
    answer: AIMessage = model.invoke(question)
    print(f"[{label}]", type(answer).__name__, "|", answer.text)
    usage = answer.usage_metadata or {}
    print("    토큰(입력/출력):", usage.get("input_tokens"), "/", usage.get("output_tokens"),
          "| 종료 이유:", answer.response_metadata.get("finish_reason"))
# [ChatOpenAI] AIMessage | 오늘은 월요일입니다.
#     토큰(입력/출력): 22 / 49 | 종료 이유: stop
# [ChatAnthropic] AIMessage | 죄송하지만 저는 실시간 날짜 정보에 접근할 수 없어서 오늘이 무슨 요일인지 정확히 알려드릴 수 없습니다.
#     토큰(입력/출력): 34 / 65 | 종료 이유: end_turn
# [init(openai)] AIMessage | 오늘은 월요일입니다.
#     토큰(입력/출력): 22 / 40 | 종료 이유: stop
# [init(anthropic)] AIMessage | 죄송하지만 저는 실시간 날짜를 알 수 없어서 오늘이 무슨 요일인지 정확히 알려드릴 수 없어요. 휴대폰이나 컴퓨터의 달력을 확인해 주세요.
#     토큰(입력/출력): 34 / 88 | 종료 이유: end_turn
#   ← 문장과 토큰 수는 실행할 때마다 다르다. 호출 방법과 반환 타입이 넷 모두 같다는 점을 본다
#   ← 모델에는 시계가 없다. 요일을 답했더라도 추측이다. 실제 날짜를 알려 주려면 Tool이 필요하다(05번)
#   ← 토큰 수는 usage_metadata에 같은 키로 들어 있다. 종료 이유의 값(stop, end_turn)은 제조사가 준 그대로다

# max_tokens를 10으로 줄여 보라. 답이 끊기거나 비고, 종료 이유가 length(OpenAI)·max_tokens(Anthropic)로 바뀐다.
# init_chat_model("google_genai:gemini-2.5-flash")를 실행해 보라. langchain-google-genai가 없어 ImportError가 난다.
# init_chat_model(CLAUDE_MODEL)처럼 "anthropic:"을 빼 보라. 모델 이름이 claude로 시작하면 제조사를 추론해 그대로 동작한다.
# max_tokens를 max_token으로 잘못 적어 보라. 만들 때는 경고만 나오고, invoke에서 제조사 SDK가 거부한다.
# for chunk in claude_by_init.stream(question): print(chunk.text, end="")를 실행해 보라. 13번처럼 응답이 조각으로 도착한다.
