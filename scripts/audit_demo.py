"""Audit both demo projects (and the guided fixes) and write a plain-text log to docs/logs/audit_demo.txt."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from researchforge.auditor import audit  # noqa: E402
from researchforge.demo_builder import DEMO_ROOT, GUIDED_FIXES  # noqa: E402
from researchforge.graph import build_graph  # noqa: E402
from researchforge.loader import load_project  # noqa: E402


def dump(title, project, lines):
    res = audit(project)
    g = build_graph(project, res)
    lines.append(f"=== {title}: overall {res.overall.value} counts {res.counts} fingerprint {res.fingerprint[:16]}")
    for cl in project.claims:
        lines.append(f"  claim {cl.id}: {g.nodes[cl.id]['status'].value}")
    for v in res.verifications:
        lines.append(f"  {v.id}: {v.status.value} | {v.message}")
    for f in res.findings:
        if f.status.value != "PASS":
            lines.append(f"  [{f.status.value}] {f.check_id} {f.code} {f.object_id}: {f.message}")
    return res


def main():
    lines: list[str] = []
    dump("DEMO_CLEAN", load_project(DEMO_ROOT / "DEMO_CLEAN"), lines)
    proj = load_project(DEMO_ROOT / "DEMO_CONFLICT")
    dump("DEMO_CONFLICT (as loaded)", proj, lines)
    for i, (label, fn) in enumerate(GUIDED_FIXES, 1):
        proj = fn(proj)
        lines.append(f"--- fix {i}: {label}")
    dump("DEMO_CONFLICT (after guided fixes)", proj, lines)
    out = ROOT / "docs" / "logs" / "audit_demo.txt"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("\n".join(lines) + "\n", encoding="utf-8")


if __name__ == "__main__":
    try:
        main()
    except Exception:  # noqa: BLE001
        import traceback
        out = ROOT / "docs" / "logs" / "audit_demo.txt"
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text("EXCEPTION\n" + traceback.format_exc(), encoding="utf-8")
