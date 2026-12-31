"""The adaptive RAG graph.

analyze -> general                               (no lookup)
        -> retrieve / web_search -> grade -> generate
                                          -> rewrite -> same source again (bounded)
                                          -> no_answer
"""
from datetime import date

from langgraph.graph import END, START, StateGraph

from src.config.prompts import PROMPTS
from src.core import config
from src.core.tracking import note
from src.db import get_store
from src.llms import gemini
from src.models.llm_outputs import Grade, RouteDecision
from src.models.state import GraphState
from src.rag import citations
from src.rag.hybrid import get_index
from src.rag.reranker import rerank
from src.tools.web_search import web_search


def _history(state: GraphState) -> str:
    return "\n".join(f"{m['role']}: {m['content'][:500]}" for m in state.get("history", [])) or "(none)"


def analyze(state: GraphState) -> GraphState:
    question = state["question"]
    index = get_index(state["session_id"])
    documents = get_store().list_documents(state["session_id"]) if index else []
    candidates = index.search(question) if index else []
    decision = gemini.call_structured(
        "route",
        PROMPTS["route"].format(
            today=date.today().isoformat(),
            documents="; ".join(
                d["name"] + (f" ({d['description']})" if d["description"] else "") for d in documents
            ) or "none",
            history=_history(state),
            excerpts="\n---\n".join(c["text"][:500] for c in candidates[:4]) or "(none)",
            question=question,
        ),
        RouteDecision,
    )
    route = decision.route if decision else ("index" if index else "general")
    standalone = (decision.standalone_question.strip() if decision else "") or question
    if route == "index" and not index:
        route = "general"
    note(route=route)
    return {
        "route": route, "question": standalone, "query": standalone, "rewrites": 0,
        "candidates": candidates, "searched_query": question,
    }


def retrieve(state: GraphState) -> GraphState:
    query, found = state["query"], state["candidates"]
    if query != state["searched_query"]:  # otherwise reuse what the router already fetched
        index = get_index(state["session_id"])
        found = index.search(query) if index else []
    return {"candidates": found, "searched_query": query, "sources": rerank(query, found)}


def search_web(state: GraphState) -> GraphState:
    return {"sources": web_search(state["query"])}


def grade(state: GraphState) -> GraphState:
    if not state["sources"]:
        return {"relevant": False}
    result = gemini.call_structured(
        "grade",
        PROMPTS["grade"].format(
            sources=citations.format_sources(state["sources"]), question=state["question"]
        ),
        Grade,
    )
    # If grading itself fails, let the generator decide: it may still say "not in the sources".
    return {"relevant": result is None or result.relevant == "yes"}


def rewrite(state: GraphState) -> GraphState:
    query = gemini.call_text(
        "rewrite",
        PROMPTS["rewrite"].format(
            source="document" if state["route"] == "index" else "web",
            question=state["question"], query=state["query"],
        ),
    )
    rewrites = state["rewrites"] + 1
    note(rewrites=rewrites)
    return {"query": query or state["question"], "rewrites": rewrites}


def generate(state: GraphState) -> GraphState:
    raw = gemini.call_text(
        "generate",
        PROMPTS["generate"].format(
            today=date.today().isoformat(),
            sources=citations.format_sources(state["sources"]), question=state["question"],
        ),
    )
    answer, cited = citations.resolve(raw, state["sources"])
    return {"answer": answer, "citations": cited}


def no_answer(state: GraphState) -> GraphState:
    where = "your documents" if state["route"] == "index" else "a web search"
    note(no_answer=True)
    return {"answer": f"I couldn't find the answer to that in {where}.", "citations": []}


def general(state: GraphState) -> GraphState:
    answer = gemini.call_text(
        "generate",
        PROMPTS["general"].format(
            today=date.today().isoformat(), history=_history(state), question=state["question"]
        ),
    )
    return {"answer": answer, "citations": [], "sources": []}


def after_grade(state: GraphState) -> str:
    if state["relevant"]:
        return "generate"
    return "rewrite" if state["rewrites"] < config.MAX_REWRITES else "no_answer"


def build_graph():
    graph = StateGraph(GraphState)
    for name, node in {
        "analyze": analyze, "retrieve": retrieve, "web_search": search_web, "grade": grade,
        "rewrite": rewrite, "generate": generate, "no_answer": no_answer, "general": general,
    }.items():
        graph.add_node(name, node)
    by_source = {"index": "retrieve", "search": "web_search"}
    graph.add_edge(START, "analyze")
    graph.add_conditional_edges("analyze", lambda s: s["route"], {**by_source, "general": "general"})
    graph.add_edge("retrieve", "grade")
    graph.add_edge("web_search", "grade")
    graph.add_conditional_edges("grade", after_grade, ["generate", "rewrite", "no_answer"])
    graph.add_conditional_edges("rewrite", lambda s: s["route"], by_source)
    for name in ("generate", "no_answer", "general"):
        graph.add_edge(name, END)
    return graph.compile()


rag_graph = build_graph()


def answer_question(question: str, session_id: str, history: list[dict] | None = None) -> GraphState:
    return rag_graph.invoke(
        {"question": question, "session_id": session_id, "history": history or []}
    )
