import operator
from typing import Annotated, TypedDict

from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import StateGraph, START, END
from langgraph.types import Command, interrupt
from langgraph.runtime import Runtime
from dataclasses import dataclass, field

@dataclass
class State:
    log: Annotated[list[str], operator.add] = field(default_factory=lambda: [])
    keyword:list[str] = field(default_factory=lambda: ["python", "ai", "java"])  
    #input_msg:str = "hello"
    
@dataclass
class Context:
    db:str ="gsc db"
    
@dataclass
class MyInputSchema:
    input_msg:str = "hello gsc"


def t1(state: State, runtime:Runtime[Context]): print(runtime.context.db); print(state.input_msg);return {"log": [state.keyword[0]]}
def t2(state: State): return {"log": [state.keyword[1]]}
def t3(state: State): return {"log": [state.keyword[2]]}


builder = StateGraph(State,Context, input_schema=MyInputSchema)
builder.add_node(t1); builder.add_node(t2); builder.add_node(t3)
builder.add_edge(START, "t1"); builder.add_edge(START, "t2"); builder.add_edge(START, "t3")
builder.add_edge(["t1", "t2", "t3"], END)
g = builder.compile(checkpointer=InMemorySaver())

config = {"configurable": {"thread_id": "demo"}}

# 1차: 세 노드가 같은 슈퍼스텝에서 각각 interrupt → __interrupt__에 3개가 온다.
result = g.invoke(State(), config, context=Context(), input=MyInputSchema())
print(result)
