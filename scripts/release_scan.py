"""Scan Git index blobs, or a commit with --ref, for secrets and private strings.

Writes docs/logs/release_scan.txt (index) or docs/logs/release_scan_commit.txt
(commit). Exit code 1 means a hard finding; 2 means the scan could not run.
The text rules do not examine image pixels or image metadata.

Optional project-specific patterns go in the untracked release_scan.local.json:
    {"hard": {"<label>": "<regex>"}, "soft": {"<label>": "<regex>"}}
"""
import argparse
import json
import re
import subprocess
import sys
from pathlib import Path, PurePosixPath

ROOT = Path(__file__).resolve().parent.parent
LOCAL_RULES = ROOT / "release_scan.local.json"
HARD = {
    # Path prefixes are split so that this file can scan itself without matching its own rules.
    "local absolute path": re.compile(r"[A-Za-z]:[\\/]+(Users|Documents and Settings)[\\/]|/" r"Users/[^/\s]+/|/" r"home/[^/\s]+/", re.I),
    "CJK character": re.compile("[\u3400-\u9fff]"),
    "API key / token": re.compile(r"(sk-[A-Za-z0-9_-]{20,}|A(?:KIA|SIA)[0-9A-Z]{16}|gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{30,}|xox[baprs]-[A-Za-z0-9-]{10,}|AIza[0-9A-Za-z_-]{30,})"),
    # Split the header names so the rule definition doesn't match itself.
    "bearer / cookie": re.compile(r"(Bearer\s+[A-Za-z0-9._-]{20,}|Set-" r"Cookie:|session_" r"id=|password\s*=\s*['\"][^'\"]+['\"])", re.I),
    "private key": re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
}
SOFT: dict[str, re.Pattern] = {}
TEXT_SUFFIX = {".py", ".md", ".txt", ".json", ".toml", ".csv", ".hook", ".yml", ".yaml"}
TEXT_NAMES = {".gitignore", ".gitattributes", "LICENSE"}


def git(*args: str) -> bytes:
    return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, check=True).stdout


def load_local_rules() -> str:
    if not LOCAL_RULES.exists():
        return "local rules file: NOT FOUND, the project-specific rules were not applied"
    data = json.loads(LOCAL_RULES.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or set(data) - {"hard", "soft"}:
        raise ValueError("invalid local rules object")
    counts = []
    for key, builtins in (("hard", HARD), ("soft", SOFT)):
        rules = data.get(key, {})
        if not isinstance(rules, dict) or any(not isinstance(p, str) for p in rules.values()):
            raise ValueError(f"invalid {key} rules")
        if set(rules) & builtins.keys():
            raise ValueError(f"duplicate {key} rule label")
        builtins.update((label, re.compile(pattern)) for label, pattern in rules.items())
        counts.append(len(rules))
    return f"local rules file: applied ({counts[0]} hard, {counts[1]} soft)"


def tracked_blobs(ref: str | None = None) -> dict[str, str]:
    """Return path -> blob id for one Git object snapshot, never from the worktree."""
    if Path(git("rev-parse", "--show-toplevel").decode("utf-8").strip()).resolve() != ROOT:
        raise ValueError("Git root differs from the project root")
    if ref is None:
        output = git("ls-files", "--stage", "-z")
    else:
        commit = git("rev-parse", "--verify", "--end-of-options", f"{ref}^{{commit}}").decode("ascii").strip()
        output = git("ls-tree", "-r", "-z", "--full-tree", commit)
    files = {}
    for record in output.decode("utf-8").split("\0"):
        if not record:
            continue
        meta, path = record.split("\t", 1)
        mode, oid, stage = meta.split() if ref is None else (meta.split()[0], meta.split()[2], meta.split()[1])
        if mode not in {"100644", "100755"} or stage != ("0" if ref is None else "blob") or path in files:
            raise ValueError(f"not a regular, resolved Git entry: {path!r}")
        files[path] = oid
    if not files:
        raise ValueError("Git snapshot is empty; use the release staging step first")
    return files


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ref", help="commit or tag to scan instead of the Git index")
    parser.add_argument("--require-local-rules", action="store_true")
    args = parser.parse_args()
    hard, soft, images = [], [], []
    scanned = 0
    try:
        if args.require_local_rules and not LOCAL_RULES.is_file():
            raise ValueError("release_scan.local.json is required but missing")
        local_line = load_local_rules()
        files = tracked_blobs(args.ref)
        for rel, oid in sorted(files.items()):
            path = PurePosixPath(rel)
            if path.suffix == ".png":
                images.append(rel)
                continue
            if path.suffix.lower() not in TEXT_SUFFIX and path.name not in TEXT_NAMES:
                hard.append(f"HARD  {rel} [unexpected file type]")
                continue
            try:
                text = git("cat-file", "blob", oid).decode("utf-8")
            except UnicodeDecodeError:
                hard.append(f"HARD  {rel} [not UTF-8]")
                continue
            scanned += 1
            for n, line in enumerate(text.splitlines(), 1):
                for findings, rules, level in ((hard, HARD, "HARD"), (soft, SOFT, "SOFT")):
                    for label, pattern in rules.items():
                        if pattern.search(line):
                            findings.append(f"{level:4}  {rel}:{n} [{label}]")
    except (OSError, subprocess.CalledProcessError, ValueError, re.error) as exc:
        print(f"Release scan could not run: {exc}", file=sys.stderr)
        return 2
    lines = [f"source: {'commit ' + args.ref if args.ref else 'Git index blob objects'}",
             f"files in snapshot: {len(files)}", f"text files scanned: {scanned}",
             f"hard findings: {len(hard)}", f"soft findings (manual review): {len(soft)}", local_line,
             "", *hard, "", *soft, "", f"PNG files for separate metadata and visual review: {len(images)}", *images]
    filename = "release_scan_commit.txt" if args.ref else "release_scan.txt"
    out = ROOT / "docs" / "logs" / filename
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    print("\n".join(lines[:6]))
    return 1 if hard else 0


if __name__ == "__main__":
    sys.exit(main())
