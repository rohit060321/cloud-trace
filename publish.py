"""Publish the tested main branch to a new private GitHub repository."""

import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory

OWNER = "rohit060321"
REPO = OWNER + "/cloud-trace"


def run(*args, cwd=None):
    return subprocess.run(
        args, cwd=cwd, check=True, text=True, stdout=subprocess.PIPE
    ).stdout.strip()


def main():
    root = Path(__file__).resolve().parent
    if run("gh", "api", "user", "--jq", ".login") != OWNER:
        raise SystemExit("Switch GitHub CLI to " + OWNER)
    with TemporaryDirectory() as tmp:
        source = root if (root / ".git").exists() else root / "history.bundle"
        project = Path(tmp) / "cloud-trace"
        run("git", "clone", "--branch", "main", str(source), str(project))

        def check(*args):
            print(run(*args, cwd=project))

        import sys

        check(sys.executable, "-m", "pytest", "-q")
        check(sys.executable, "evaluate.py")
        check("git", "remote", "remove", "origin")
        check(
            "gh",
            "repo",
            "create",
            REPO,
            "--private",
            "--source=.",
            "--remote=origin",
            "--description",
            "Evidence-verified AWS incident investigation with Python and AWS Lambda",
        )
        check("git", "push", "origin", "main")
        local = run("git", "rev-parse", "HEAD", cwd=project)
        if run("gh", "api", f"repos/{REPO}/commits/main", "--jq", ".sha") != local:
            raise SystemExit("Remote verification failed")
        print("Verified https://github.com/" + REPO, local)


if __name__ == "__main__":
    main()
