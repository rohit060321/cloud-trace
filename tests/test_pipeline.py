import json
from pathlib import Path

import pytest

from app.evidence import Case


@pytest.fixture
def raw():
    return json.loads(Path("examples/case.json").read_text())


def test_order(raw):
    raw["Records"] *= 2
    assert [e.eventID for e in Case(**raw).Records] == ["edit", "issue", "read"]


def test_conflict(raw):
    raw["Records"].append(dict(raw["Records"][0], eventName="Other"))
    with pytest.raises(ValueError):
        Case(**raw)


def test_chain(raw):
    from app.reconstruct import Investigation

    i = Investigation(Case(**raw))
    assert i.links["read"][0]["source"].endswith("/Mira")
    assert i.diffs()["edit"]["added"][0]["Action"] == "s3:GetObject"
    assert ["target-role", "edit"] in i.timeline[-1]["links"]
    raw["Records"].pop()
    assert Investigation(Case(**raw)).gaps
