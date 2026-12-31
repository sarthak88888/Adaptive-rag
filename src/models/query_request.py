from typing import Annotated

from pydantic import BaseModel, Field, StringConstraints

# Knowing a session id is what grants access to it, so short guessable ids are refused.
SESSION_ID_PATTERN = r"^[A-Za-z0-9_-]{16,64}$"


class QueryRequest(BaseModel):
    query: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]
    session_id: str = Field(pattern=SESSION_ID_PATTERN)
