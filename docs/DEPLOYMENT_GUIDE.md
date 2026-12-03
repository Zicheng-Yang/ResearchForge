# Deployment guide: Streamlit Community Cloud

Status: **deployed.** Live at <https://researchforge-science.streamlit.app/> (deployed from <https://github.com/Zicheng-Yang/ResearchForge>, branch `main`, Python 3.13). Verified from outside on 3 December 2026.

## What the owner did

1. Confirmed the MIT licence (see `LICENSE`).
2. Created the **public** GitHub repository and pushed this project: <https://github.com/Zicheng-Yang/ResearchForge> (see "Publishing checklist").
3. Signed in at <https://share.streamlit.io> with the GitHub account that owns the repository and deployed the app.

## Deploy

1. Choose **Create app**, then **Deploy a public app from GitHub**.
2. Repository: your public repository. Branch: `main`. Main file path: `app.py`.
3. Under **Advanced settings**, choose Python 3.13 (the deployed app runs 3.13.18). No secrets are needed. Leave the secrets box empty.
4. Deploy. The first build installs `requirements.txt`.
5. The app URL is <https://researchforge-science.streamlit.app/>. Open it in a private browser window (no login) and run the steps in `docs/JUDGE_TEST_INSTRUCTIONS.md`.
6. Put the URL into the Devpost form and into the README.

The app is free to use and has no login. Community Cloud puts idle apps to sleep. Open the app shortly before the judging period so it is awake, and check it again during the judging period.

## Why it should deploy without changes

- Entry point `app.py` in the repository root.
- Dependencies are in `requirements.txt` with lower bounds only.
- `.streamlit/config.toml` sets the theme and upload limit and needs no secrets.
- Demo data are files in `demo_data/` and are marked `-text` in `.gitattributes`, so line endings do not change their SHA-256.
- The app writes no files to the repository. Uploaded projects go to a temporary folder.
- A fresh virtual environment installed from `requirements.txt` without errors, and `pip check` reported no conflicts (Windows, Python 3.13.1, 2 December 2026; recorded in `delivery/TEST_RESULTS.md`).

## Known deployment risks

| Risk | Mitigation |
|---|---|
| Lower-bound dependency pins resolve to whatever is newest on the build system. | The tested versions are in `delivery/TEST_RESULTS.md`. If a later version breaks the app, pin those versions in `requirements.txt`. |
| The build system's C library decides which versions are available. The current releases of pandas, NumPy and SciPy ship Linux wheels that need glibc 2.28 or newer; on an older system pip installs older releases instead (pandas 2.3.2, NumPy 2.2.6, SciPy 1.16.3 on 2 December 2026). | The 261-test suite of the first release candidate passed with both sets on Windows. The second set was not re-run for the 432-test and 474-test suites of the second and third candidates (see `delivery/TEST_RESULTS.md`). After the first deployment, compare the package versions in the build log with the tested ones. |
| Tested on Windows; the cloud runs Linux. | The hosted app was driven end to end on 3 December 2026 (Python 3.13.18, Linux x86-64): both demo projects, the first two guided corrections, the three labelled statuses and all three report formats matched the reference values of the release candidate. The full pytest suite was not re-run on the cloud (see `delivery/TEST_RESULTS.md`). |
| Windows line endings in a Git checkout could change demo file hashes. | `.gitattributes` marks `demo_data/**` as `-text`. The test `test_demo_generator_reproduces_committed_files` fails if bytes differ. |
| Cold start of a sleeping app. | Open the app before judging starts. |
| Python version on the cloud differs from the tested one (3.13.1). | Streamlit's documentation says Community Cloud defaults to 3.12 and supports every Python release that still gets security updates. The deployed app runs Python 3.13 (3.13.18 on the cloud on 3 December 2026). 3.12 has not been tested. |

## Publishing checklist (done on 3 December 2026)

- [x] Read `delivery/PUBLIC_RELEASE_MANIFEST.txt` and confirm which files go public.
- [x] Confirm `.kiro/` is committed and not ignored (`git check-ignore .kiro` prints nothing).
- [x] Confirm `.venv/`, `env_check/`, `references/`, `QA_GEMINI_R3/`, `QA_GEMINI_R2_FINAL/` and everything in `delivery/` except the three public documents are not in the pushed tree (`delivery/PUBLIC_RELEASE_MANIFEST.txt` lists what is public).
- [x] Create the public GitHub repository and push: <https://github.com/Zicheng-Yang/ResearchForge>.
- [x] Check that GitHub shows the MIT licence in the About box.
- [x] Deploy as above and test the hosted URL: <https://researchforge-science.streamlit.app/> (verified from outside on 3 December 2026).
