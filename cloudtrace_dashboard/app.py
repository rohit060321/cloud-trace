import json
from pathlib import Path

import streamlit as st

from cloudtrace_dashboard.reports import (
    claim_evidence_ids,
    claims,
    events,
    filter_events,
    filters,
    flow_edges,
    identity_relationships,
    load_reports,
    related_ids,
)

st.set_page_config(page_title="CloudTrace | Investigation", layout="wide")
st.markdown("""<style>
.stApp{background:#0b1220;color:#e5edf7}.block-container{max-width:1440px;padding-top:1.5rem}
[data-testid="stMetric"]{background:#111c2d;border:1px solid #26364b;padding:14px;border-radius:8px}
</style>""", unsafe_allow_html=True)
st.title("CLOUDTRACE  /  Investigation console")
st.caption("Evidence-backed AWS incident reconstruction · deterministic findings")
directory = Path(st.sidebar.text_input("Reports directory", "reports"))
loaded, errors = load_reports(directory)
for error in errors:
    st.sidebar.warning(f"{error['name']}: {error['error']}")
if not loaded:
    st.info("No readable reports found. Generate one with `python cloudtrace.py examples/case.json --claims examples/claims.json`.")
    st.stop()
choice = st.sidebar.selectbox("Investigation", range(len(loaded)), format_func=lambda n: loaded[n]["name"])
item, report = loaded[choice], loaded[choice]["data"]
timeline, results = events(report), claims(report)
options = filters(report)
summary = report.get("summary", {}) if isinstance(report.get("summary"), dict) else {}
st.subheader(item["name"])
st.caption(f"Source: {report.get('source', 'unknown')}  ·  SHA-256: {report.get('sha256', 'unavailable')}")
cols = st.columns(5)
for col, (label, value) in zip(cols, [("Events", len(timeline)), ("Claims", len(results)), ("Supported", summary.get("SUPPORTED", 0)), ("Contradicted", summary.get("CONTRADICTED", 0)), ("Unknown", summary.get("UNKNOWN", 0))]):
    col.metric(label, value)
verdicts = sorted({str(r.get("verdict", "UNKNOWN")) for r in results})
with st.sidebar:
    verdict_filter = st.multiselect("Verdict", verdicts, default=verdicts)
    type_filter = st.multiselect("Event type", options["event_types"], default=options["event_types"])
    identity_filter = st.multiselect("Identity", options["identities"], default=options["identities"])
    resource_filter = st.multiselect("Resource", options["resources"], default=options["resources"])
    query = st.text_input("Search identity, resource or claim")
filtered_events = filter_events(timeline, type_filter, identity_filter, resource_filter, query)
filtered_claims = [r for r in results if (r.get("verdict") or "UNKNOWN") in verdict_filter and (not query or query.casefold() in json.dumps(r.get("claim") if isinstance(r.get("claim"), dict) else {}, default=str).casefold())]
st.subheader("Investigation flow")
if not timeline:
    st.info("This report has no timeline events.")
else:
    flow_edges_set = set(flow_edges(report))
    for event in filtered_events:
        eid = event.get("id") or "unidentified"
        incoming = [src for src, dst in flow_edges_set if dst == eid]
        outgoing = [dst for src, dst in flow_edges_set if src == eid]
        st.markdown(f"**{event.get('action') or 'Event'}** · `{eid}`  \n{event.get('time') or 'time unavailable'}  \nActor: `{event.get('actor') or 'unavailable'}`  \nResource: `{event.get('resource') or 'unavailable'}`")
        st.caption(f"Direct recorded links: {', '.join(incoming + outgoing) if incoming or outgoing else 'none'}")
        if outgoing: st.markdown("↓")
    gaps = report.get("gaps")
    if isinstance(gaps, list) and gaps: st.warning("Unresolved investigation gaps: " + " · ".join(str(g) for g in gaps))
tabs = st.tabs(["Timeline & evidence", "Identity", "Permission changes", "Claims", "Raw report"])
with tabs[0]:
    if filtered_events:
        selected = st.selectbox("Select event", filtered_events, format_func=lambda e: f"{e.get('time','?')} · {e.get('action','?')} · {e.get('id','?')}")
        st.json({"timestamp": selected.get("time"), "actor": selected.get("actor"), "event_type": selected.get("action"), "resource": selected.get("resource"), "related_ids": related_ids(selected, report), "links": selected.get("links", []), "error": selected.get("error")})
        associated = [r for r in results if selected.get("id") in (r.get("evidence_ids") if isinstance(r.get("evidence_ids"), list) else []) or (isinstance(r.get("claim"), dict) and selected.get("id") in [r["claim"].get(k) for k in ("event", "before", "later")])]
        st.write("Claims associated by report IDs:", len(associated))
        for r in associated: st.write(r.get("verdict"), r.get("claim"), "Verifier evidence:", r.get("evidence_ids", []))
        st.caption("Claim co-evidence IDs are shown with each claim; they do not create event-flow edges.")
with tabs[1]:
    relationships = identity_relationships(report)
    if relationships:
        for link in relationships:
            st.markdown(f"Principal `{link['principal'] or 'unavailable'}` → role **{link['role'] or 'unavailable'}** → session `{link['session_arn'] or 'unavailable'}` → issuer event `{link['issuer_id'] or 'unavailable'}` → access event `{link['event_id']}`")
    else: st.info("No complete identity/session relationships are present in this report.")
with tabs[2]:
    st.info("Policy statement coverage only. This is not complete AWS effective-authorization analysis.")
    changes = report.get("changes")
    changes = changes if isinstance(changes, dict) else {}
    if not changes: st.info("No policy changes were reconstructed.")
    for event_id, change in changes.items():
        if not isinstance(change, dict):
            st.warning(f"Policy change {event_id} has an invalid report structure.")
            continue
        snapshots = change.get("snapshots")
        snapshots = snapshots if isinstance(snapshots, list) else []
        removed = change.get("removed") if isinstance(change.get("removed"), list) else []
        added = change.get("added") if isinstance(change.get("added"), list) else []
        st.markdown(f"**{event_id}** · {change.get('role') or 'role unavailable'} · snapshots: {', '.join(str(x) for x in snapshots if isinstance(x, str))}")
        left, right = st.columns(2)
        left.markdown("Removed statements (before)"); left.json(removed)
        right.markdown("Added statements (after)"); right.json(added)
with tabs[3]:
    if not filtered_claims: st.info("No claims match these filters.")
    for index, result in enumerate(filtered_claims):
        claim = result.get("claim", {})
        claim = claim if isinstance(claim, dict) else {}
        status = result.get("verdict", "UNKNOWN")
        with st.expander(f"{status} · {claim.get('kind','Claim')} · {claim.get('event','event unavailable')}"):
            st.write(claim); st.write(result.get("reason", "Reason unavailable"))
            st.write("Verifier evidence IDs:", result.get("evidence_ids", []))
            citation_validation = result.get("citation_validation")
            st.write("Citation validation:", citation_validation if isinstance(citation_validation, dict) else {"status": "UNAVAILABLE"})
            evidence_ids = result.get("evidence_ids")
            evidence_ids = evidence_ids if isinstance(evidence_ids, list) else []
            evidence_events = [e for e in timeline if e.get("id") in evidence_ids]
            if evidence_events:
                target = st.selectbox("Open timeline evidence", evidence_events, format_func=lambda e: f"{e.get('action') or 'Event'} · {e.get('id') or '?'} · {e.get('time') or '?'}", key=f"claim_evidence_{index}")
                st.json({"timestamp": target.get("time"), "actor": target.get("actor"), "event_type": target.get("action"), "resource": target.get("resource"), "related_ids": related_ids(target, report)})
            co_evidence = claim_evidence_ids({"id": claim.get("event")}, report)
            if co_evidence: st.caption("Other verifier evidence IDs for this event: " + ", ".join(co_evidence))
with tabs[4]: st.json(report)
