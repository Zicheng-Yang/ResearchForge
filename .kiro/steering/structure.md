---
inclusion: always
---

# Repository structure

```
app.py                     Streamlit entry point
requirements.txt           runtime and test dependencies
researchforge/             core library (no Streamlit except ui/ and plots.py)
  ui/                      Streamlit pages
demo_data/                 DEMO_CLEAN and DEMO_CONFLICT (synthetic, generated)
scripts/                   generate_demo_data.py, launch_check.py, run_tests.py
tests/                     pytest and Hypothesis tests
docs/                      submission material, deployment, security, test records
.kiro/specs/researchforge/ requirements.md, design.md, tasks.md
.kiro/steering/            product.md, tech.md, structure.md
.kiro/hooks/               Kiro hooks
.streamlit/config.toml     theme
```

Rules:

- New computation goes into `researchforge/`, never into `app.py`.
- New check codes are documented in `requirements.md` before they are implemented.
- Generated artefacts (logs, caches, `.venv`, uploads) are excluded by `.gitignore`. `.kiro/` must never be excluded.
- Test and run logs live in `docs/logs/` and are written by scripts, not by hand.
