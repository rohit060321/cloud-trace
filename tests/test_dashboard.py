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


def test_load_reports_valid_and_malformed(tmp_path):
    (tmp_path / "ok.json").write_text('{"timeline": []}', encoding="utf-8")
    (tmp_path / "bad.json").write_text("{broken", encoding="utf-8")
    (tmp_path / "array.json").write_text("[]", encoding="utf-8")
    reports, errors = load_reports(tmp_path)
    assert [report["name"] for report in reports] == ["ok.json"]
    assert {error["name"] for error in errors} == {"array.json", "bad.json"}


def test_empty_and_partial_report(tmp_path):
    assert load_reports(tmp_path) == ([], [])
    assert events({}) == [] and claims({}) == []


def test_event_sorting_and_relationships():
    report = {"timeline": [{"id": "read", "time": "2", "links": [["session", "issue"]]}, {"id": "issue", "time": "1"}], "sessions": {"read": [{"issuer": "issue"}]}, "results": [{"evidence_ids": ["read", "issue"]}]}
    ordered = events(report)
    assert [row["id"] for row in ordered] == ["issue", "read"]
    assert related_ids(ordered[1], report) == ["issue"]


def test_nested_malformed_fields_and_filter_transformations():
    report = {"timeline": [{"id": "a", "action": "GetObject", "actor": "user", "resource": "bucket/key", "links": None}, {"id": "b", "action": "PutRolePolicy", "actor": None, "resource": None}], "results": None, "sessions": None}
    options = filters(report)
    assert options["identities"] == ["user"]
    assert options["resources"] == ["bucket/key"]
    assert [e["id"] for e in filter_events(events(report), identities=["user"])] == ["a"]
    assert flow_edges(report) == []
    assert identity_relationships(report) == []


def test_identity_relationship_uses_reported_session_data():
    report = {"timeline": [{"id": "issue", "actor": "arn:user"}, {"id": "read", "actor": "arn:session"}], "sessions": {"read": [{"issuer": "issue", "role": "arn:role", "source": "arn:user"}]}}
    assert identity_relationships(report) == [{"principal": "arn:user", "role": "arn:role", "session_arn": "arn:session", "issuer_id": "issue", "event_id": "read"}]
    assert flow_edges(report) == [("issue", "read")]


def test_empty_selected_filters_match_nothing():
    rows = [{"id": "1", "action": "GetObject", "actor": "user", "resource": "bucket/key"}]
    assert filter_events(rows, event_types=[]) == []
    assert filter_events(rows, identities=[]) == []
    assert filter_events(rows, resources=[]) == []
    assert filter_events(rows) == rows


def test_claim_coevidence_does_not_create_flow_edge():
    report = {"timeline": [{"id": "a"}, {"id": "b"}], "results": [{"evidence_ids": ["a", "b"]}]}
    assert claim_evidence_ids({"id": "a"}, report) == ["b"]
    assert flow_edges(report) == []


def test_malformed_session_and_policy_shapes_are_ignored():
    report = {"timeline": [{"id": "a", "links": None}], "sessions": {"a": [None, "bad"]}, "changes": {"a": None}, "results": [{"evidence_ids": None}]}
    assert related_ids(report["timeline"][0], report) == []
    assert identity_relationships(report) == []
    assert flow_edges(report) == []
