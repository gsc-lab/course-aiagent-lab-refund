from langgraph.graph import StateGraph, START, END
from dataclasses import dataclass, field
from langgraph.types import Send
from langgraph.runtime import Runtime
from typing import Annotated
from operator import add

@dataclass
class State:
    msg:Annotated[list[str], add] = field(default_factory=list)

@dataclass(frozen=True)
class ServerInfo:
    name:str = "gsc"
    
    
def t1(state:State, runtime:Runtime[ServerInfo]): 
    print("t1", runtime.context.name); 
    return {"msg": ["gscnas"]}    
def t2(state:State): print("t2"); return {"msg":["t2"]}
def t3(state:State): print("t3"); return {"msg":["t3"]}
def t4(state:State): print("t4"); return {"msg":["t4"]}


builder:StateGraph[State, ServerInfo] = StateGraph(State, ServerInfo)
builder.add_node(t1)
builder.add_edge(START, "t1")
builder.add_edge("t1", END)

g = builder.compile()

g.invoke(State(), context=ServerInfo())

