---
inclusion: always
---

# Technology

- Python 3.11 to 3.13. The local virtual environment is `.venv` (Python 3.13). Use `.venv\Scripts\python.exe` directly. Do not rely on activation scripts.
- UI: Streamlit. Charts: Plotly. Data: pandas, NumPy, SciPy. Units: Pint. Graph: NetworkX.
- Tests: pytest and Hypothesis. Streamlit `AppTest` for UI smoke tests.
- No `eval`, `exec` or `compile` on user input. Expressions go through `researchforge/safe_expr.py`.
- Dataset paths must be relative to the project folder. Reject absolute paths and `..` escapes.
- Hash files with SHA-256 over raw bytes. Demo CSV files are marked `-text` in `.gitattributes` so line endings do not change hashes.
- Keep the core (`researchforge/*.py` except `ui/` and `plots.py`) free of Streamlit imports so it can be tested without a UI.
- Dependencies must be free, open source and installable with `pip install -r requirements.txt`.

## Conventions

- Type hints on public functions. Dataclasses for records.
- Findings are created through `Finding(...)` with a check code from `requirements.md` R4.
- Every new check needs a unit test and, if it concerns data consistency, a Hypothesis property.
- Run tests with `.venv\Scripts\python.exe -m pytest -q` from the project root.
- Do not write secrets, tokens, personal paths or private data into the repository.
