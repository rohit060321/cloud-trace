"""Single-window synthetic evidence. Reject conflicting records rather than guessing."""

from typing import Annotated

from pydantic import AwareDatetime, BaseModel, Field, model_validator

Name = Annotated[str, Field(min_length=1, max_length=512, pattern=r"^\S+$")]


class Actor(BaseModel):
    arn: Name
    accessKeyId: Name | None = None


class Response(BaseModel):
    credentials: dict | None = None
    assumedRoleUser: dict | None = None


class Event(BaseModel):
    eventID: Name
    eventTime: AwareDatetime
    eventName: Name
    eventSource: Name
    userIdentity: Actor
    requestParameters: dict = Field(default_factory=dict)
    responseElements: Response | None = None
    errorCode: Name | None = None
    resourceArn: Name | None = None


class Snapshot(BaseModel, extra="forbid"):
    id: Name
    time: AwareDatetime
    role: Name
    statements: list[dict]


class Case(BaseModel, extra="forbid"):
    Records: list[Event] = Field(min_length=1, max_length=500)
    snapshots: list[Snapshot] = Field(default_factory=list, max_length=100)

    @model_validator(mode="after")
    def unique(self):
        index = {}
        for e in self.Records:
            if index.setdefault(e.eventID, e) != e:
                raise ValueError("Conflicting event IDs")
        ids = set(index)
        for s in self.snapshots:
            if s.id in ids:
                raise ValueError("Ambiguous evidence ID")
            ids.add(s.id)
        self.Records = sorted(index.values(), key=lambda e: (e.eventTime, e.eventID))
        return self
