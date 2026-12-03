"""Project loading, safe path resolution, SHA-256 hashing and CSV import."""
from __future__ import annotations

import csv
import hashlib
import io
import json
import math
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath, PureWindowsPath

import numpy as np
import pandas as pd

from .models import Dataset, Project

MAX_CSV_BYTES = 5 * 1024 * 1024
MANIFEST_NAME = "project.json"


class ProjectLoadError(Exception):
    """The project manifest could not be read."""


class CSVImportError(Exception):
    """The CSV file could not be imported."""


class UnsafePathError(Exception):
    """A dataset path is absolute or leaves the project folder."""


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def load_project(path: str | Path) -> Project:
    """Load a project from a folder containing project.json, or from a manifest path."""
    p = Path(path)
    manifest = p / MANIFEST_NAME if p.is_dir() else p
    if not manifest.exists():
        raise ProjectLoadError(f"manifest not found: {manifest.name}")
    try:
        text = manifest.read_text(encoding="utf-8")
        data = json.loads(text)
    except UnicodeDecodeError as exc:
        raise ProjectLoadError(f"manifest is not valid UTF-8: {exc}") from exc
    except json.JSONDecodeError as exc:
        raise ProjectLoadError(f"manifest is not valid JSON: {exc}") from exc
    try:
        return Project.from_dict(data, base_dir=manifest.parent)
    except (ValueError, TypeError) as exc:
        raise ProjectLoadError(f"manifest structure error: {exc}") from exc


def save_project(project: Project, folder: str | Path) -> Path:
    """Write the project manifest to `folder/project.json` (LF line endings)."""
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    out = folder / MANIFEST_NAME
    text = json.dumps(project.to_dict(), indent=2, ensure_ascii=False) + "\n"
    with open(out, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)
    return out


def resolve_dataset_path(project: Project, dataset: Dataset) -> Path:
    """Resolve a dataset path inside the project folder. Raises UnsafePathError otherwise."""
    if project.base_dir is None:
        raise UnsafePathError("project has no base folder")
    raw = str(dataset.path).strip() if dataset.path is not None else ""
    if not raw:
        raise UnsafePathError("dataset path is empty")
    if PurePosixPath(raw).is_absolute() or PureWindowsPath(raw).is_absolute() or PureWindowsPath(raw).drive:
        raise UnsafePathError(f"absolute paths are not allowed: {raw!r}")
    base = Path(project.base_dir).resolve()
    target = (base / raw).resolve()
    try:
        target.relative_to(base)
    except ValueError as exc:
        raise UnsafePathError(f"path leaves the project folder: {raw!r}") from exc
    return target


@dataclass
class LoadedTable:
    df: pd.DataFrame
    # {"row": int, "column": str, "raw": str, "reason": "missing" | "non-numeric" | "non-finite"}; rows count data rows from 1
    invalid_cells: list[dict] = field(default_factory=list)
    text_columns: list[str] = field(default_factory=list)
    n_rows: int = 0

    @property
    def columns(self) -> list[str]:
        return list(self.df.columns)

    @property
    def has_invalid(self) -> bool:
        return bool(self.invalid_cells)


def _invalid_reason(raw: str) -> str:
    """Why a cell could not be used as a number: it is empty, it is not a number, or it is NaN or infinity."""
    if not raw.strip():
        return "missing"
    try:
        number = float(raw)
    except ValueError:
        return "non-numeric"
    return "non-finite" if not math.isfinite(number) else "non-numeric"


def read_csv_table(source: Path | str | bytes) -> LoadedTable:
    """Read a CSV into float columns. Non-numeric, empty and non-finite cells become NaN and are listed."""
    if isinstance(source, (bytes, bytearray)):
        raw = bytes(source)
    else:
        path = Path(source)
        try:
            size = path.stat().st_size
        except OSError as exc:
            raise CSVImportError(f"cannot access file: {exc}") from exc
        if size > MAX_CSV_BYTES:
            raise CSVImportError(f"file larger than {MAX_CSV_BYTES // (1024 * 1024)} MB limit")
        raw = path.read_bytes()
    if len(raw) > MAX_CSV_BYTES:
        raise CSVImportError(f"file larger than {MAX_CSV_BYTES // (1024 * 1024)} MB limit")
    if not raw.strip():
        raise CSVImportError("file is empty")
    if b"\x00" in raw[:4096]:
        raise CSVImportError("file looks binary, not CSV text")
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise CSVImportError(f"file is not UTF-8 text: {exc}") from exc
    header_line = next((ln for ln in text.splitlines() if ln.strip() and not ln.lstrip().startswith("#")), "")
    try:
        header = [h.strip() for h in next(csv.reader([header_line]))] if header_line else []
    except (csv.Error, StopIteration) as exc:
        raise CSVImportError(f"cannot parse CSV header: {exc}") from exc
    if len(set(header)) != len(header):
        raise CSVImportError("CSV has duplicate column names")
    try:
        df = pd.read_csv(
            io.StringIO(text),
            dtype=str,
            comment="#",
            skipinitialspace=True,
            keep_default_na=False,
            skip_blank_lines=True,
        )
    except (pd.errors.EmptyDataError, pd.errors.ParserError) as exc:
        raise CSVImportError(f"cannot parse CSV: {exc}") from exc
    df.columns = [str(c).strip() for c in df.columns]
    if len(df.columns) == 0 or len(df) == 0:
        raise CSVImportError("CSV has no data rows")
    if len(set(df.columns)) != len(df.columns):
        raise CSVImportError("CSV has duplicate column names")

    numeric: dict[str, np.ndarray] = {}
    invalid: list[dict] = []
    text_cols: list[str] = []
    for col in df.columns:
        values = pd.to_numeric(df[col].str.strip(), errors="coerce").to_numpy(dtype=float)
        finite = np.isfinite(values)
        if not finite.any():
            text_cols.append(col)
            continue
        for i in np.flatnonzero(~finite):
            raw = str(df[col].iloc[i])
            invalid.append({"row": int(i) + 1, "column": col, "raw": raw, "reason": _invalid_reason(raw)})
        values = np.where(finite, values, np.nan)
        numeric[col] = values
    if not numeric:
        raise CSVImportError("CSV has no numeric columns")
    return LoadedTable(pd.DataFrame(numeric), invalid, text_cols, len(df))
