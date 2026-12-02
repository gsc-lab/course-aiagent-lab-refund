from langchain_openai import ChatOpenAI
from langchain_anthropic import ChatAnthropic
from langchain.chat_models import init_chat_model, BaseChatModel
from langchain.tools import tool, BaseTool
from langchain_core.runnables import Runnable
from langchain.messages import AIMessage, ToolMessage, HumanMessage, AnyMessage
from typing import Any, Callable, TypedDict
from dotenv import load_dotenv


load_dotenv()


model_gpt = "gpt-6.2-sol"
model_claude = "claude-haiku-5-5"

@tool
def get_gsc(grade:int)->int|None:
    """글로벌시스템융합과 학생수를 반환하는 함수"""
    if grade == 1:
        return 10
    elif grade == 2:
        return 20
    elif grade == 3:
        return 30
    
class ProfInfo(TypedDict):
    name:str
    t_grade:int
    
@tool
def get_prof()->list[ProfInfo]:
    """글로벌시스템융합과 교수 목록"""
    return [ProfInfo(name="정영철", t_grade=1), ProfInfo(name="홍길동", t_grade=2), ProfInfo(name="김영희", t_grade=3)]

@tool
def get_prof_email_by_name(name:str)->str|None:
    """글로벌시스템융합과 교수 이름으로 검색해서 해당 교수의 이메일 주소 반환"""
    email_list = {"정영철":"a@a.com", "홍길동":"b@a.com", "김영희":"c@a.com"}
    return email_list[name]

tool_list: list[BaseTool] = [get_gsc, get_prof, get_prof_email_by_name]
by_name: dict[str, BaseTool] = {t.name:t for t in tool_list}


msgs:list[AnyMessage] = [HumanMessage("글로벌시스템융합과 1학년 학생 수와 1학년 담당 교수의 이메일 주소는?")]

llm: BaseChatModel = init_chat_model(model_claude, max_tokens = 1000)
llm_bind_tool:Runnable[Any, AIMessage] = llm.bind_tools(tool_list)

response1 = llm_bind_tool.invoke(msgs)
msgs.append(response1)

print(response1.tool_calls, "\n\n")
for content in response1.content:
    print(content, "\n\n\n")
    
  
for tool in response1.tool_calls:
    result:ToolMessage = by_name[tool.get('name')].invoke(tool)
    msgs.append(result)

response2 = llm_bind_tool.invoke(msgs)

msgs:list[AnyMessage] = [HumanMessage("글로벌시스템융합과 1학년 학생 수와 1학년 담당 교수의 이메일 주소는?")]
while True:
    response:AIMessage = llm_bind_tool.invoke(msgs)
    msgs.append(response)
    
    if response.tool_calls:
        for tool in response.tool_calls:
            result:ToolMessage = by_name[tool.get('name')].invoke(tool)
            msgs.append(result)
    else:
        print(response.text)
        break
    
