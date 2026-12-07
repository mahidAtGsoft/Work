from datetime import datetime, timedelta

from pydantic import BaseModel, ConfigDict, Field

INT32_MAX = 2_147_483_647  # Postgres INTEGER; larger values would be a DB error instead of a 422


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class TicketCreate(_Strict):
    # no created_by / status / agent_id here: the server sets those, never the caller
    customer_id: int = Field(gt=0, le=INT32_MAX)
    issue: str = Field(min_length=1, max_length=2000)


class ServeRequest(_Strict):
    agent_id: int = Field(gt=0, le=INT32_MAX)


class TicketOut(BaseModel):
    id: int
    customer_id: int
    agent_id: int | None
    created_by: int | None
    issue: str
    status: str
    created_at: datetime
    resolved_at: datetime | None


class EventOut(BaseModel):
    event_type: str
    agent: str
    created_at: datetime


class TeamStatOut(BaseModel):
    team: str
    resolved_count: int
    avg_time: timedelta


class IntakeResult(BaseModel):
    saved_ticket_ids: list[int]
    channel_errors: list[str]
