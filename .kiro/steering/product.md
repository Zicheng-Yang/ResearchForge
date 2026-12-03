---
inclusion: always
---

# Product: ResearchForge

ResearchForge is a Scientific Evidence & Reproducibility Auditor. It checks whether the claims, data files, equations, parameters, boundary conditions and figures of a small research project agree with each other, and whether the numbers can be recomputed.

Built for Kiroween 2026, Frankenstein category. Entry type: AI-assisted development. The software has no runtime AI features.

## Principles

1. Honest claims. A `PASS` means the automated rules passed. Never write that the software proves, validates or confirms a scientific theory.
2. Real computation. Every status shown in the UI or reports comes from code that ran on the loaded inputs. Never hard-code a check result.
3. Statuses are exactly `PASS`, `WARNING`, `FAIL`, `NOT_VERIFIED`. Anything the software cannot check is `NOT_VERIFIED`, not `PASS`.
4. Synthetic data only. All demo data are generated from scratch and labelled `SYNTHETIC DEMO DATA`. Never import or copy data, code, figures or conclusions from other research projects.
5. No login, no API key, no network call at run time.
6. English UI and documents, written for international judges.

## Audience

Researchers and reviewers who want to check a project's evidence trail, and hackathon judges who want to try a complete workflow in under three minutes.

## Out of scope

Interfaces to finite-element or other solver software, runtime LLM calls, multi-agent runtimes, user accounts, paid services.
