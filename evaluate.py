"""Fixed claims isolate the verifier. No model is sampled in this experiment."""

import json
from pathlib import Path

from runtime.app.run import investigate


def compare(case, batch, truth):
    rows = investigate(json.dumps(case).encode(), json.dumps(batch))["results"]
    ids = {r["eventID"] for r in case["Records"]}
    if len(truth) != len(rows):
        raise ValueError("Label count mismatch")
    masks = {
        "All claims": [True] * len(rows),
        "Existing citations": [
            bool(r["claim"]["citations"]) and ids.issuperset(r["claim"]["citations"])
            for r in rows
        ],
        "Verified": [r["verdict"] == "SUPPORTED" for r in rows],
    }
    for name, mask in masks.items():
        bad = sum(
            kept and label != "SUPPORTED"
            for kept, label in zip(mask, truth, strict=True)
        )
        print(
            f"{name:20} accepted {sum(mask)}/{len(rows)}   unsupported among accepted {bad}/{sum(mask)}"
            if any(mask)
            else name + " accepted none"
        )
    if [r["verdict"] for r in rows] != truth:
        raise ValueError("Verifier disagrees with fixture labels")


if __name__ == "__main__":

    def load(name):
        return json.loads(Path("examples", name + ".json").read_bytes())

    compare(load("case"), load("claims"), load("labels"))
