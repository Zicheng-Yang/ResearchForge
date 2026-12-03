import hashlib
import json
from pathlib import Path

import numpy as np
import pytest

from researchforge.loader import (CSVImportError, MAX_CSV_BYTES, ProjectLoadError, UnsafePathError, load_project, read_csv_table,
                                  resolve_dataset_path, save_project, sha256_bytes, sha256_file)
from researchforge.models import Dataset, Project


# ---- manifest ------------------------------------------------------------------------------------

def test_demo_projects_load(clean, conflict):
    assert clean.project_id == "DEMO_CLEAN" and clean.synthetic
    assert conflict.project_id == "DEMO_CONFLICT" and conflict.synthetic
    assert len(clean.claims) == 3 and len(conflict.claims) == 7


def test_missing_manifest(tmp_path):
    with pytest.raises(ProjectLoadError):
        load_project(tmp_path)


def test_invalid_json(tmp_path):
    (tmp_path / "project.json").write_text("{ not json", encoding="utf-8")
    with pytest.raises(ProjectLoadError):
        load_project(tmp_path)


def test_manifest_must_be_an_object(tmp_path):
    (tmp_path / "project.json").write_text("[1, 2]", encoding="utf-8")
    with pytest.raises(ProjectLoadError):
        load_project(tmp_path)


def test_manifest_lists_must_be_lists(tmp_path):
    (tmp_path / "project.json").write_text(json.dumps({"project_id": "X", "claims": "oops"}), encoding="utf-8")
    with pytest.raises(ProjectLoadError):
        load_project(tmp_path)


def test_non_utf8_manifest(tmp_path):
    (tmp_path / "project.json").write_bytes(b"\xff\xfe\x00bad")
    with pytest.raises(ProjectLoadError):
        load_project(tmp_path)


def test_save_and_reload_round_trip(clean, tmp_path):
    save_project(clean, tmp_path)
    again = load_project(tmp_path)
    assert again.to_dict() == clean.to_dict()
    assert again.canonical_hash() == clean.canonical_hash()


def test_unknown_manifest_keys_are_ignored(tmp_path):
    (tmp_path / "project.json").write_text(json.dumps({"project_id": "X", "parameters": [{"id": "P", "bogus": 1}]}), encoding="utf-8")
    assert load_project(tmp_path).parameters[0].id == "P"


# ---- hashing -------------------------------------------------------------------------------------

def test_sha256_matches_hashlib(tmp_path):
    f = tmp_path / "a.bin"
    f.write_bytes(b"abc" * 1000)
    assert sha256_file(f) == hashlib.sha256(b"abc" * 1000).hexdigest()
    assert sha256_bytes(b"abc") == hashlib.sha256(b"abc").hexdigest()


# ---- path safety ----------------------------------------------------------------------------------

@pytest.mark.parametrize("bad", ["/etc/passwd", "C:\\Windows\\win.ini", "C:/x.csv", "../outside.csv", "sub/../../outside.csv", "", "  "])
def test_unsafe_dataset_paths_rejected(tmp_path, bad):
    proj = Project("X", base_dir=tmp_path)
    with pytest.raises(UnsafePathError):
        resolve_dataset_path(proj, Dataset("D", path=bad))


def test_safe_relative_path_resolves(tmp_path):
    proj = Project("X", base_dir=tmp_path)
    p = resolve_dataset_path(proj, Dataset("D", path="data/run.csv"))
    assert Path(p).is_relative_to(tmp_path.resolve())


# ---- CSV import ------------------------------------------------------------------------------------

def test_reads_normal_csv():
    t = read_csv_table(b"x,y\n1,2\n3,4\n5,6\n")
    assert t.n_rows == 3 and t.columns == ["x", "y"] and not t.has_invalid
    assert t.df["y"].tolist() == [2.0, 4.0, 6.0]


def test_comments_and_bom_are_handled():
    t = read_csv_table("\ufeff# comment\nx,y\n1,2\n# inner comment\n3,4\n".encode("utf-8"))
    assert t.n_rows == 2 and t.columns == ["x", "y"]


def test_invalid_cells_are_listed_with_positions():
    t = read_csv_table(b"x,y\n1,2\n3,n/a\n5,\n7,nan\n9,inf\n")
    assert t.has_invalid
    found = {(c["row"], c["column"]) for c in t.invalid_cells}
    assert found == {(2, "y"), (3, "y"), (4, "y"), (5, "y")}
    assert np.isnan(t.df["y"].iloc[1])


def test_text_columns_are_separated():
    t = read_csv_table(b"label,y\na,1\nb,2\nc,3\n")
    assert t.text_columns == ["label"] and t.columns == ["y"]


@pytest.mark.parametrize("payload", [b"", b"   \n  ", b"x,y\n", b"\x00\x01\x02binary", b"a,b\nfoo,bar\nbaz,qux\n", b"x,x\n1,2\n", b"\xff\xfe\xfa"])
def test_unreadable_csv_raises(payload):
    with pytest.raises(CSVImportError):
        read_csv_table(payload)


def test_oversize_csv_raises():
    with pytest.raises(CSVImportError):
        read_csv_table(b"x\n" + b"1\n" * (MAX_CSV_BYTES // 2 + 10))


def test_missing_file_raises(tmp_path):
    with pytest.raises(CSVImportError):
        read_csv_table(tmp_path / "nope.csv")


def test_demo_csv_files_read(clean):
    from researchforge.loader import resolve_dataset_path as rp
    for ds in clean.datasets:
        t = read_csv_table(rp(clean, ds))
        assert t.n_rows == 11 and not t.has_invalid and set(t.columns) == set(ds.columns)
