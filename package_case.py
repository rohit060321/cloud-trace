"""Bundle the sample evidence and replay claims for an atomic upload."""

import json
from pathlib import Path

if __name__ == "__main__":
    path = Path("reports/upload.json")
    path.parent.mkdir(exist_ok=True)
    path.write_text(
        json.dumps(
            {
                name: json.loads(Path(f"examples/{name}.json").read_bytes())
                for name in ("case", "claims")
            },
            indent=2,
        ),
        encoding="utf8",
    )
    print(path)
