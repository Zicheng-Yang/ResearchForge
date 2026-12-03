# Judge test instructions

Time needed: about five minutes. No login, no API key, no installation if you use the hosted app.

Hosted app: `https://researchforge-science.streamlit.app/`. Source: `https://github.com/Zicheng-Yang/ResearchForge`.

To run locally instead: `python -m pip install -r requirements.txt`, then `python -m streamlit run app.py`.

All data in the demo are synthetic and are labelled `SYNTHETIC DEMO DATA` in the app.

## Steps

| # | Do this | You should see | What it shows |
|---|---|---|---|
| 1 | On **Overview**, press **Start guided demo: DEMO_CONFLICT**. | The app opens **Consistency Audit**. Overall status `FAIL`. Counts: 19 FAIL, 2 NOT_VERIFIED, 3 WARNING, 37 PASS. | The audit runs on load. The numbers come from code, not from a stored result. |
| 2 | Read the **Claims** table (columns *Claim status* and *Numerical check*). | CL_1, CL_2, CL_3, CL_4, CL_6, CL_7 are `FAIL`. CL_5 is `NOT_VERIFIED`. | A claim takes the worst status of everything it depends on. |
| 3 | In **Trace an issue to its source**, choose `RF-NUM-001 ... CL_1`. | A message such as "nrmse = 682.2 > tolerance 0.05" and a hint that the prediction is a constant factor of the data. | Recomputed numbers and a diagnosis. |
| 4 | Choose `RF-BCX-001 ... DS_LOAD`. | "Dataset DS_LOAD was acquired under boundary condition BC_PINNED ('simply-supported'), but equation EQ_DEFL is only valid for 'fixed-free'", and the chain `CL_1 -> ... -> DS_LOAD`. | Traceability from claim to the faulty record. |
| 5 | Open **Evidence Graph**. Select `CL_1`. | A layered graph. Failing records are red. The source chains of CL_1 are listed. | The evidence graph. |
| 6 | Open **Numerical Verification**, select `VR_CL_1`. | Data points, theory curve, residual bars, metrics table. Hover a point. Three labelled statuses: *Numerical check* `FAIL`, *Status of claim CL_1* `FAIL`, *Overall audit status* `FAIL`. | Plots made from the CSV at run time. The numerical check looks at the numbers only; the status of the claim also looks at the evidence, the data files, the parameters and the boundary conditions. |
| 7 | Back on **Consistency Audit**, press **Apply next correction** nine times (or **Apply all remaining**). | After each step the audit runs again, and no finding other than the ones that step fixes disappears. Two steps are special: the first (unit of the modulus) removes nothing by itself, because the numeric failure also needs the length corrected in the second step; the second step removes eight findings at once (the numeric failure of four claims, and the length mismatch reported for each of the four datasets that declare it). From then on until the fifth step, the *Numerical check* of `VR_CL_1` reads `PASS` while the *Claim status* of CL_1 reads `FAIL`, and the Numerical Verification page adds a red note that other checks on the claim are still open (the boundary condition of its data set until the fourth step, and a duplicated evidence record until the fifth). At the end CL_1, CL_2 and CL_4 are `PASS`, CL_3 is `WARNING`, CL_5 is `NOT_VERIFIED`, CL_6 and CL_7 stay `FAIL`. | Fix, recompute, update. A passing calculation does not make a passing claim. Defects that need new files remain open on purpose. |
| 8 | Open **Numerical Verification**, tab **Edit inputs and recompute**. Change `P_E` value from 200 to 100 and press **Apply edits and recompute**. | `VR_CL_1` flips to `FAIL` and the NRMSE rises. Set it back to 200 and it returns to `PASS`. | Input edits recompute real results. |
| 9 | Open **Data Explorer**, source *Upload a CSV*. Upload any CSV with two numeric columns. | A plot with a linear fit, residuals and a provenance table with the file SHA-256. | CSV import. |
| 10 | Open **Export Report**. Download Markdown and JSON. | Reports with file hashes, computations, all checks, issues, unfinished verifications, edit log, versions, UTC time, and a fingerprint. | Reproducibility report. |
| 11 | On **Consistency Audit**, press **Reset project**, then **Load DEMO_CLEAN** on Overview. | Overall `PASS`, 35 checks passed, no issues. | Negative control: clean data produce no false alarms. |

## Where to look for Kiro usage

Open the `.kiro/` folder in the repository: `specs/researchforge/` (requirements, design, tasks), `steering/` (three files) and `hooks/`. The write-up is in `docs/KIRO_USAGE_WRITEUP.md`.

## Limits you may run into

- The checks decide consistency, not truth. PASS never means a theory is proven.
- Claims are structured records. The app does not read prose.
- Long messages are cut off in the findings table. Use the trace panel to read them in full.
- A claim and its numerical check have separate statuses. When a claim is `FAIL` and its numerical check is `PASS`, the app shows both and adds a note. This is intended: the numbers can agree while the evidence chain is still broken.
- An invalid cell in a data file is reported with its row, its column and the kind of problem (missing, not a number, not finite). The file is not used for a calculation until the cell is fixed; the other problems of the same file, such as a load outside the validity range of the equation, are still reported.
- Data Explorer shows one file per figure. Several CSV files cannot be combined in one plot in this version.
- A file that changed after its hash was pinned is drawn in orange, with a banner above the plot.
- The formula calculator rejects anything outside arithmetic, constants, symbols and `sqrt`, `abs`, `sin`, `cos`, `exp`, `log`, with a message that says why (for example a function with the wrong number of arguments). It never runs code.
