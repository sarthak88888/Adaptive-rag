from typing import Literal

from pydantic import BaseModel, Field


class RouteDecision(BaseModel):
    route: Literal["index", "general", "search"] = Field(description="Where to answer from")
    standalone_question: str = Field(description="The question, understandable on its own")


class Grade(BaseModel):
    relevant: Literal["yes", "no"] = Field(
        description="'yes' if the sources help answer the question, otherwise 'no'"
    )
