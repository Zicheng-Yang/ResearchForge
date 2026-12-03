import shutil
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from researchforge.auditor import audit  # noqa: E402
from researchforge.demo_builder import DEMO_ROOT  # noqa: E402
from researchforge.loader import load_project  # noqa: E402
from researchforge.models import Status  # noqa: E402


@pytest.fixture
def clean():
    """DEMO_CLEAN loaded read-only from demo_data (tests must not touch its files)."""
    return load_project(DEMO_ROOT / "DEMO_CLEAN")


@pytest.fixture
def conflict():
    return load_project(DEMO_ROOT / "DEMO_CONFLICT")


@pytest.fixture
def clean_copy(tmp_path):
    """A writable copy of DEMO_CLEAN in a temporary folder."""
    dest = tmp_path / "DEMO_CLEAN"
    shutil.copytree(DEMO_ROOT / "DEMO_CLEAN", dest)
    return load_project(dest)


def hits(result, check_id=None, status=None, obj=None, code=None):
    """Findings matching all given filters."""
    out = []
    for f in result.findings:
        if check_id and f.check_id != check_id:
            continue
        if status is not None and f.status != status:
            continue
        if obj and f.object_id != obj:
            continue
        if code and f.code != code:
            continue
        out.append(f)
    return out


def non_pass(result):
    return [f for f in result.findings if f.status != Status.PASS]
