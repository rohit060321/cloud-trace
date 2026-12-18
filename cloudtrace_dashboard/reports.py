"""Read existing CloudTrace JSON reports without depending on the engine."""
import json
from pathlib import Path


def load_reports(directory="reports"):
    reports, errors = [], []
    for path in sorted(Path(directory).glob("*.json"), key=lambda p: p.name.lower()):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            if not isinstance(data, dict):
                raise TypeError("report root must be a JSON object")
            reports.append({"name": path.name, "path": path, "data": data})
        except (OSError, UnicodeError, json.JSONDecodeError, TypeError, ValueError) as exc:
            errors.append({"name": path.name, "error": str(exc)})
    return reports, errors


def _mapping(value):
    return value if isinstance(value, dict) else {}


def events(report):
    rows = _mapping(report).get("timeline", [])
    rows = [row for row in rows if isinstance(row, dict)] if isinstance(rows, list) else []
    return sorted(rows, key=lambda row: (str(row.get("time") or ""), str(row.get("id") or "")))


def claims(report):
    rows = _mapping(report).get("results", [])
    return [row for row in rows if isinstance(row, dict)] if isinstance(rows, list) else []


def related_ids(event, report):
    event, report = _mapping(event), _mapping(report)
    found = []
    links = event.get("links")
    if isinstance(links, list):
        found.extend(link[1] for link in links if isinstance(link, list) and len(link) > 1 and isinstance(link[1], str))
    sessions = _mapping(report.get("sessions"))
    hops = sessions.get(event.get("id"), []) if isinstance(sessions, dict) else []
    if isinstance(hops, list):
        found.extend(hop["issuer"] for hop in hops if isinstance(hop, dict) and isinstance(hop.get("issuer"), str))
    changes = _mapping(report.get("changes"))
    change = changes.get(event.get("id"), {}) if isinstance(changes, dict) else {}
    if isinstance(change, dict) and isinstance(change.get("snapshots"), list):
        found.extend(x for x in change["snapshots"] if isinstance(x, str))
    return list(dict.fromkeys(x for x in found if x != event.get("id")))


def claim_evidence_ids(event, report):
    event_id = _mapping(event).get("id")
    found = []
    for result in claims(report):
        evidence = result.get("evidence_ids")
        if isinstance(evidence, list) and event_id in evidence:
            found.extend(x for x in evidence if isinstance(x, str) and x != event_id)
    return list(dict.fromkeys(found))


def filters(report):
    timeline, results = events(report), claims(report)
    identities = sorted({str(e.get("actor")) for e in timeline if e.get("actor")})
    resources = sorted({str(e.get("resource")) for e in timeline if e.get("resource")})
    return {
        "verdicts": sorted({str(r.get("verdict") or "UNKNOWN") for r in results}),
        "event_types": sorted({str(e.get("action") or "Unknown") for e in timeline}),
        "identities": identities,
        "resources": resources,
    }


def identity_relationships(report):
    rows, sessions = [], _mapping(_mapping(report).get("sessions"))
    by_id = {e.get("id"): e for e in events(report) if e.get("id")}
    for event_id, hops in sessions.items():
        if not isinstance(hops, list):
            continue
        event = by_id.get(event_id, {})
        for hop in hops:
            if not isinstance(hop, dict):
                continue
            issuer_id = hop.get("issuer")
            issuer = by_id.get(issuer_id, {})
            rows.append({"principal": hop.get("source") or issuer.get("actor"), "role": hop.get("role"), "session_arn": event.get("actor"), "issuer_id": issuer_id, "event_id": event_id})
    return rows


def flow_edges(report):
    """Edges only from recorded event links and session issuer references."""
    report = _mapping(report)
    known = {e.get("id") for e in events(report) if e.get("id")}
    edges = []
    for event in events(report):
        for related in _direct_event_ids(event, report):
            if related in known:
                edges.append((related, event.get("id")))
    return list(dict.fromkeys(edges))


def _direct_event_ids(event, report):
    event, report = _mapping(event), _mapping(report)
    found = []
    links = event.get("links")
    if isinstance(links, list):
        found.extend(link[1] for link in links if isinstance(link, list) and len(link) > 1 and isinstance(link[1], str))
    hops = _mapping(report.get("sessions")).get(event.get("id"), [])
    if isinstance(hops, list):
        found.extend(hop["issuer"] for hop in hops if isinstance(hop, dict) and isinstance(hop.get("issuer"), str))
    return list(dict.fromkeys(found))


def filter_events(rows, event_types=None, identities=None, resources=None, query=""):
    event_types = None if event_types is None else set(event_types)
    identities = None if identities is None else set(identities)
    resources = None if resources is None else set(resources)
    query = str(query or "").casefold()
    return [e for e in rows if (event_types is None or e.get("action") in event_types) and (identities is None or e.get("actor") in identities) and (resources is None or e.get("resource") in resources) and (not query or query in str(e).casefold())]
