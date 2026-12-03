"""Capture screenshots of the running app with headless Microsoft Edge or Chrome (no extra dependency).

Writes PNG files to docs/screenshots/ and a log to docs/logs/screenshots.json.
Uses the deep links ?demo=...&page=... so each page can be captured without clicking.
"""
import json
import os
import subprocess
import sys
import time
import urllib.request
from pathlib import Path
from urllib.parse import quote

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "docs" / "screenshots"
LOGS = ROOT / "docs" / "logs"
PORT = 8592

BROWSERS = [
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
]

SHOTS = [
    ("01_overview_start", "", "Overview"),
    ("02_overview_conflict_loaded", "DEMO_CONFLICT", "Overview"),
    ("03_consistency_audit_conflict", "DEMO_CONFLICT", "Consistency Audit"),
    ("04_evidence_graph_conflict", "DEMO_CONFLICT", "Evidence Graph"),
    ("05_numerical_verification_conflict", "DEMO_CONFLICT", "Numerical Verification"),
    ("06_data_explorer_clean", "DEMO_CLEAN", "Data Explorer"),
    ("07_numerical_verification_clean", "DEMO_CLEAN", "Numerical Verification"),
    ("08_export_report_clean", "DEMO_CLEAN", "Export Report"),
]


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    LOGS.mkdir(parents=True, exist_ok=True)
    browser = next((b for b in BROWSERS if os.path.exists(b)), None)
    log = {"browser": browser, "shots": []}
    if browser is None:
        log["error"] = "no Edge or Chrome found"
        (LOGS / "screenshots.json").write_text(json.dumps(log, indent=2), encoding="utf-8")
        return 1
    server = subprocess.Popen([sys.executable, "-m", "streamlit", "run", "app.py", "--server.headless", "true", "--server.port", str(PORT),
                               "--browser.gatherUsageStats", "false"], cwd=ROOT, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        for _ in range(60):
            try:
                with urllib.request.urlopen(f"http://localhost:{PORT}/_stcore/health", timeout=2) as r:
                    if r.read().decode().strip() == "ok":
                        break
            except Exception:  # noqa: BLE001
                time.sleep(1)
        # warm-up: the first session compiles the app and often screenshots a loading skeleton
        try:
            subprocess.run([browser, "--headless=new", "--disable-gpu", "--window-size=800,600", "--virtual-time-budget=20000",
                            f"--screenshot={OUT / '_warmup.png'}", f"http://localhost:{PORT}/"], timeout=90, capture_output=True)
        except subprocess.TimeoutExpired:
            pass
        for name, demo, page in SHOTS:
            url = f"http://localhost:{PORT}/?page={quote(page)}" + (f"&demo={demo}" if demo else "")
            target = OUT / f"{name}.png"
            if target.exists():
                target.unlink()
            cmd = [browser, "--headless=new", "--disable-gpu", "--hide-scrollbars", "--window-size=1600,1300",
                   "--virtual-time-budget=60000", f"--screenshot={target}", url]
            t0 = time.time()
            attempts = 0
            while attempts < 4:  # a blank loading skeleton or a half-rendered page is small: capture again
                attempts += 1
                try:
                    subprocess.run(cmd, timeout=90, capture_output=True)
                except subprocess.TimeoutExpired:
                    pass
                if target.exists() and target.stat().st_size > (150_000 if name.startswith(("03", "04", "05", "07", "08")) else 60_000):
                    break
                time.sleep(2)
            log["shots"].append({"name": name, "url": url, "attempts": attempts, "exists": target.exists(),
                                 "bytes": target.stat().st_size if target.exists() else 0, "seconds": round(time.time() - t0, 1)})
    finally:
        server.terminate()
        try:
            server.wait(timeout=10)
        except subprocess.TimeoutExpired:
            server.kill()
    (LOGS / "screenshots.json").write_text(json.dumps(log, indent=2) + "\n", encoding="utf-8")
    return 0 if all(s["exists"] for s in log["shots"]) else 1


if __name__ == "__main__":
    sys.exit(main())
