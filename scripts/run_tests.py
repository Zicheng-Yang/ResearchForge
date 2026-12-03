"""Run the pytest suite and record the real command, exit code and counts in docs/logs/.

Usage:  .venv\\Scripts\\python.exe scripts\\run_tests.py [extra pytest args]
Writes: docs/logs/pytest_latest.txt (full output) and docs/logs/pytest_latest.json (summary)
"""
import json
import re
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LOGS = ROOT / "docs" / "logs"


def main() -> int:
    LOGS.mkdir(parents=True, exist_ok=True)
    cmd = [sys.executable, "-m", "pytest", "-q", "--tb=short", "-p", "no:cacheprovider", *sys.argv[1:]]
    t0 = time.perf_counter()
    proc = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True, encoding="utf-8", errors="replace")
    elapsed = time.perf_counter() - t0
    out = proc.stdout + proc.stderr
    counts = {k: 0 for k in ("passed", "failed", "error", "skipped", "xfailed", "xpassed", "warnings")}
    for n, word in re.findall(r"(\d+) (passed|failed|error|errors|skipped|xfailed|xpassed|warnings?)", out.splitlines()[-1] if out.strip() else ""):
        key = "error" if word.startswith("error") else ("warnings" if word.startswith("warning") else word)
        counts[key] = int(n)
    summary = {
        "command": " ".join(["python", "-m", "pytest", "-q", "--tb=short", "-p", "no:cacheprovider", *sys.argv[1:]]),
        "python": sys.version.split()[0],
        "exit_code": proc.returncode,
        "counts": counts,
        "duration_s": round(elapsed, 2),
        "finished_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
    }
    (LOGS / "pytest_latest.txt").write_text(out, encoding="utf-8")
    (LOGS / "pytest_latest.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    return proc.returncode


if __name__ == "__main__":
    sys.exit(main())
