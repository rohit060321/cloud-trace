"""Only evidence determines a verdict. Citations are retained for audit."""

import re
from typing import Annotated, Literal

from pydantic import BaseModel, Field

from .evidence import Name
from .reconstruct import target


class Claim(BaseModel, extra="forbid"):
    event: Name
    citations: list[Name] = Field(max_length=20)


class Identity(Claim):
    kind: Literal["IDENTITY"]
    role: Name
    source: Name


class Temporal(Claim):
    kind: Literal["TEMPORAL"]
    before: Name


class Permission(Claim):
    kind: Literal["PERMISSION_CHANGE"]
    role: Name
    later: Name


class Reference(Claim):
    kind: Literal["REFERENCE"]
    action: Name
    resource: Name


class Claims(BaseModel, extra="forbid"):
    claims: list[
        Annotated[
            Identity | Temporal | Permission | Reference, Field(discriminator="kind")
        ]
    ] = Field(min_length=1, max_length=40)


def patterns(value):
    values = value if isinstance(value, list) else [value]
    if not values or not all(
        isinstance(v, str) and v and "${" not in v for v in values
    ):
        raise ValueError
    return values


def matches(pattern, value):
    return (
        re.fullmatch(re.escape(pattern).replace(r"\*", ".*").replace(r"\?", "."), value)
        is not None
    )


def coverage(pair, event):
    a, b = pair
    if (
        not event.resourceArn
        or event.eventSource != "s3.amazonaws.com"
        or event.eventName != "GetObject"
    ):
        return None
    found = False
    for s in a.statements + b.statements:
        if (
            set(s) - {"Sid", "Effect", "Action", "Resource"}
            or s.get("Effect") != "Allow"
        ):
            return None
        try:
            actions = patterns(s.get("Action"))
            resources = patterns(s.get("Resource"))
        except ValueError:
            return None
        if (
            s not in a.statements
            and any(matches(p.lower(), "s3:getobject") for p in actions)
            and any(matches(p, event.resourceArn) for p in resources)
        ):
            found = True
    return found


def verify(i, c):
    ids = []

    def result(value, reason):
        return {
            "claim": c.model_dump(),
            "verdict": {True: "SUPPORTED", False: "CONTRADICTED", None: "UNKNOWN"}[
                value
            ],
            "reason": reason,
            "evidence_ids": ids,
        }

    e = i.events.get(c.event)
    if not e:
        return result(None, "event missing")
    ids.append(e.eventID)
    if isinstance(c, Reference):
        if e.eventName != c.action:
            return result(False, "action differs")
        if not e.resourceArn:
            return result(None, "resource absent")
        return result(e.resourceArn == c.resource, "action and resource comparison")
    if isinstance(c, Identity):
        hops = i.links[c.event]
        if not hops:
            return result(None, "missing session link")
        hop = hops[0]
        ids.append(hop["issuer"])
        return result(
            (hop["role"], hop["source"]) == (c.role, c.source),
            "immediate issuer and role comparison",
        )
    later = i.events.get(c.before if isinstance(c, Temporal) else c.later)
    if not later:
        return result(None, "second event missing")
    ids.append(later.eventID)
    delta = (later.eventTime - e.eventTime).total_seconds()
    if abs(delta) <= 1:
        return result(None, "within one second tolerance")
    if isinstance(c, Temporal) or delta < 0:
        return result(delta > 0, "eventTime order")
    if not target(e):
        return result(None, "requires successful PutRolePolicy with target")
    if target(e) != c.role:
        return result(False, "different target role")
    hops = i.links[later.eventID]
    if not hops:
        return result(None, "later session unresolved")
    ids.append(hops[0]["issuer"])
    if hops[0]["role"] != c.role:
        return result(False, "different session role")
    pair = i.changes.get(e.eventID)
    if not pair:
        return result(None, "missing or ambiguous snapshots")
    ids.extend(s.id for s in pair)
    if pair[1].time >= later.eventTime:
        return result(None, "post-change snapshot too late")
    supported = coverage(pair, later)
    return result(
        supported,
        "unsupported policy or action"
        if supported is None
        else "added Allow comparison against action and resource",
    )
