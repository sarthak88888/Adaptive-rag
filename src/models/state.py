from typing import TypedDict


class GraphState(TypedDict, total=False):
    question: str  # the user's question, made standalone by the router
    query: str  # what is searched for; changes when a search is retried
    session_id: str
    history: list[dict]
    documents: list[dict]
    route: str
    searched_query: str  # the query that produced `candidates`
    candidates: list[dict]
    sources: list[dict]
    relevant: bool
    rewrites: int
    answer: str
    citations: list[dict]
