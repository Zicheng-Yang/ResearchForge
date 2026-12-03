# Deployment guide: Streamlit Community Cloud

Status: **prepared, not deployed.** Deployment needs the repository owner's GitHub and Streamlit accounts. Nothing has been published.

## Prerequisites (owner action)

1. Confirm the licence (MIT is the candidate in `LICENSE`).
2. Create a **public** GitHub repository and push this project (see "Publishing checklist").
3. Sign in at <https://share.streamlit.io> with the GitHub account that owns the repository.

## Deploy

1. Choose **Create app**, then **Deploy a public app from GitHub**.
2. Repository: your public repository. Branch: `main`. Main file path: `app.py`.
3. Under **Advanced settings**, choose Python 3.12 or 3.13. No secrets are needed. Leave the secrets box empty.
4. Deploy. The first build installs `requirements.txt`.
5. Open the app URL in a private browser window (no login) and run the steps in `docs/JUDGE_TEST_INSTRUCTIONS.md`.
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
| Tested on Windows only; the cloud runs Linux. | No Linux run exists. The dependency set was resolved for Linux, CPython 3.13, from the package index without errors (`delivery/TEST_RESULTS.md`). Run `docs/JUDGE_TEST_INSTRUCTIONS.md` on the hosted app before judging. |
| Windows line endings in a Git checkout could change demo file hashes. | `.gitattributes` marks `demo_data/**` as `-text`. The test `test_demo_generator_reproduces_committed_files` fails if bytes differ. |
| Cold start of a sleeping app. | Open the app before judging starts. |
| Python version on the cloud differs from the tested one (3.13.1). | Streamlit's documentation says Community Cloud defaults to 3.12 and supports every Python release that still gets security updates. Choose 3.13 in Advanced settings to match the tested version. 3.12 has not been tested. |

## Publishing checklist (owner action, not done)

- [ ] Read `delivery/PUBLIC_RELEASE_MANIFEST.txt` and confirm which files go public.
- [ ] Confirm `.kiro/` is committed and not ignored (`git check-ignore .kiro` prints nothing).
- [ ] Confirm `.venv/`, `env_check/`, `references/`, `QA_GEMINI_R3/`, `QA_GEMINI_R2_FINAL/` and everything in `delivery/` except the three public documents are not in the pushed tree (`delivery/PUBLIC_RELEASE_MANIFEST.txt` lists what is public).
- [ ] Create the public GitHub repository and push.
- [ ] Check that GitHub shows the MIT licence in the About box.
- [ ] Deploy as above and test the hosted URL.
