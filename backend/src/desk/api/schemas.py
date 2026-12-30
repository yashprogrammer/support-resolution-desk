"""What callers may send."""
from pydantic import BaseModel, Field


class Login(BaseModel):
    persona: str


class Say(BaseModel):
    text: str = Field(min_length=1, max_length=1000)
    client_id: str = Field(min_length=8, max_length=64, pattern=r"^[A-Za-z0-9-]+$")


class Decision(BaseModel):
    approve: bool
