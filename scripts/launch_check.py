"""Start the real Streamlit server, wait for its health endpoint, fetch the root page, then stop it.

Writes docs/logs/launch_check.json. Exit code 0 only if the server answered /_stcore/health with 'ok'.
Usage: python scripts/launch_check.py [port]
"""
import json
import subprocess
import sys
import time
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LOGS = ROOT / "docs" / "logs"


def main() -> int:
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8591
    LOGS.mkdir(parents=True, exist_ok=True)
    cmd = [sys.executable, "-m", "streamlit", "run", "app.py", "--server.headless", "true", "--server.port", str(port),
           "--browser.gatherUsageStats", "false"]
    result = {"command": " ".join(["python", "-m", "streamlit", "run", "app.py", "--server.headless", "true", "--server.port", str(port)]),
              "python": sys.version.split()[0], "health": None, "root_status": None, "seconds_to_ready": None, "ok": False}
    proc = subprocess.Popen(cmd, cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    t0 = time.time()
    try:
        while time.time() - t0 < 90:
            if proc.poll() is not None:
                result["error"] = f"server exited early with code {proc.returncode}"
                break
            try:
                with urllib.request.urlopen(f"http://localhost:{port}/_stcore/health", timeout=2) as r:
                    body = r.read().decode().strip()
                    if r.status == 200:
                        result["health"] = body
                        result["seconds_to_ready"] = round(time.time() - t0, 1)
                        with urllib.request.urlopen(f"http://localhost:{port}/", timeout=5) as r2:
                            result["root_status"] = r2.status
                        break
            except Exception:  # noqa: BLE001 - server not ready yet
                time.sleep(1)
        result["ok"] = result["health"] == "ok" and result["root_status"] == 200
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            proc.kill()
    result["finished_utc"] = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    (LOGS / "launch_check.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
