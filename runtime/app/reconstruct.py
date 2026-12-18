"""Named links and conservative snapshot pairing for a single incident window."""

from collections import defaultdict

from .evidence import Case


def target(e):
    if (
        e.eventSource == "iam.amazonaws.com"
        and e.eventName == "PutRolePolicy"
        and not e.errorCode
    ):
        name = e.requestParameters.get("roleName")
        if isinstance(name, str) and name:
            return ":".join(e.userIdentity.arn.split(":")[:5]) + ":role/" + name


class Investigation:
    def __init__(self, case: Case):
        self.events = {e.eventID: e for e in case.Records}
        self.sessions = defaultdict(list)
        self.changes = {}
        self.timeline = []
        self.links = {}
        self.gaps = []
        previous = {}
        for e in case.Records:
            if (
                e.eventSource == "sts.amazonaws.com"
                and e.eventName == "AssumeRole"
                and not e.errorCode
            ):
                response = e.responseElements.model_dump() if e.responseElements else {}
                key = (response.get("credentials") or {}).get("accessKeyId")
                arn = (response.get("assumedRoleUser") or {}).get("arn")
                role = e.requestParameters.get("roleArn")
                if (
                    all(isinstance(v, str) and v for v in (key, arn, role))
                    and role.replace(":iam:", ":sts:").replace(
                        ":role/", ":assumed-role/"
                    )
                    == arn.rsplit("/", 1)[0]
                ):
                    self.sessions[key].append((e, arn, role))
            if role := target(e):
                snapshots = sorted(
                    [s for s in case.snapshots if s.role == role], key=lambda s: s.time
                )
                before = [s for s in snapshots if s.time < e.eventTime]
                after = [s for s in snapshots if s.time > e.eventTime]
                if before and after:
                    a, b = before[-1], after[0]
                    edits = [
                        x
                        for x in case.Records
                        if target(x) == role and a.time <= x.eventTime <= b.time
                    ]
                    if (
                        len(edits) == 1
                        and sum(a.time <= s.time <= b.time for s in snapshots) == 2
                    ):
                        self.changes[e.eventID] = (a, b)
                if e.eventID not in self.changes:
                    self.gaps.append(f"{e.eventID}: missing or ambiguous snapshot pair")
        for e in case.Records:
            chain = self.trace(e)
            self.links[e.eventID] = chain
            links = []
            if chain:
                links.append(["session", chain[0]["issuer"]])
                links.extend(
                    ["target-role", x.eventID]
                    for x in case.Records
                    if target(x) == chain[0]["role"] and x.eventTime < e.eventTime
                )
            for label, value in [
                ("principal", e.userIdentity.arn),
                ("resource", e.resourceArn),
            ]:
                if value:
                    if (label, value) in previous:
                        links.append([label, previous[label, value]])
                    previous[label, value] = e.eventID
            self.timeline.append(
                {
                    "id": e.eventID,
                    "time": e.eventTime.isoformat(),
                    "action": e.eventName,
                    "actor": e.userIdentity.arn,
                    "resource": e.resourceArn,
                    "error": e.errorCode,
                    "links": links,
                }
            )

    def trace(self, event):
        current = event
        hops = []
        while ":assumed-role/" in current.userIdentity.arn:
            actor = current.userIdentity
            candidates = self.sessions.get(actor.accessKeyId, [])
            if len(candidates) == 1:
                issuer, arn, role = candidates[0]
                if arn == actor.arn and issuer.eventTime < current.eventTime:
                    hops.append(
                        {
                            "issuer": issuer.eventID,
                            "role": role,
                            "source": issuer.userIdentity.arn,
                        }
                    )
                    current = issuer
                    continue
            self.gaps.append(
                f"{event.eventID}: unresolved session at {current.eventID}"
            )
            break
        return hops

    def diffs(self):
        return {
            key: {
                "role": a.role,
                "snapshots": [a.id, b.id],
                "added": [x for x in b.statements if x not in a.statements],
                "removed": [x for x in a.statements if x not in b.statements],
            }
            for key, (a, b) in self.changes.items()
        }
