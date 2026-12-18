import argparse
import json
from pathlib import Path

from .run import investigate


def main():
    p = argparse.ArgumentParser(description="Verify synthetic AWS incident claims")
    p.add_argument("case", type=Path)
    group = p.add_mutually_exclusive_group(required=True)
    group.add_argument("--claims", type=Path)
    group.add_argument("--model")
    p.add_argument("--out", type=Path, default=Path("reports/report.json"))
    args = p.parse_args()
    if args.out.resolve() in [f.resolve() for f in (args.case, args.claims) if f]:
        p.error("Output would overwrite input")
    report = investigate(
        args.case.read_bytes(),
        args.claims.read_bytes() if args.claims else None,
        args.model,
    )
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(report, indent=2), encoding="utf8")
    print("CloudTrace |", report["source"], "|", report["summary"])
    for r in report["results"]:
        print(
            f"{r['verdict']:13} {r['claim']['kind']:18} {r['reason']}  {r['evidence_ids']}"
        )
    print(args.out)


if __name__ == "__main__":
    main()
