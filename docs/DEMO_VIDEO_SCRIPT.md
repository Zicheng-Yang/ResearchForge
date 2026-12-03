# Demo video script (target 2:40, hard limit under 3:00)

Rules to respect: public on YouTube, shows the app running, no third-party trademarks, no copyrighted music. Record the screen of the machine the app runs on. Use the screen recording with a voice-over, or captions only.

Numbers below come from `docs/logs/audit_demo.txt` for the release candidate. Re-check them on screen before recording.

| Time | Screen | Voice-over |
|---|---|---|
| 0:00-0:12 | Overview page, title visible. | "A research result can be wrong with every number looking fine. A unit label, a parameter, a changed file, a wrong boundary condition. ResearchForge checks them together." |
| 0:12-0:30 | Overview, the "What a PASS means" note. | "It stitches unit-aware recomputation, file integrity, an evidence graph and interactive plots into one review. These pieces exist in other tools. This combines them for one project review. PASS here means the rules passed. It never means a theory is proven. Everything on screen is synthetic demo data." |
| 0:30-0:45 | Press **Start guided demo: DEMO_CONFLICT**. Audit page opens. | "A synthetic beam with planted defects. The audit runs on load: nineteen failures, three warnings, two not verified." |
| 0:45-1:10 | Trace panel: `RF-NUM-001 CL_1`, then `RF-BCX-001 DS_LOAD`. | "Claim one predicts a deflection that is hundreds of times off. The tool says the prediction is a constant factor of the data, so look at a unit or a parameter. Another check finds that the data were taken with simple supports, but the formula is for a clamped beam." |
| 1:10-1:25 | **Evidence Graph**, select CL_1. | "Failing records are red. Select a claim and you see every chain behind it." |
| 1:25-1:45 | **Data Explorer** with DEMO_CLEAN or the verification plot. Hover a point. | "Plots are made from the CSV when the page opens. Each point shows its data row and the file hash status." |
| 1:45-2:15 | Back on **Consistency Audit**. Press **Apply next correction** twice. Open **Numerical Verification**: *Numerical check* `PASS`, *Status of claim CL_1* `FAIL`, red note under it. Back on **Consistency Audit**, press **Apply all remaining**. Show the counts and CL_1 changing to `PASS`. | "Fix a unit, a parameter. After each step every check and every calculation runs again. The numbers now agree, but the claim is still failing, because its evidence record is duplicated. The page says so: the numerical check, the status of the claim and the status of the whole audit are always shown together. Fix the record and the claim passes. Two claims stay failing, because they need a missing file and corrected data, and the tool cannot invent those." |
| 2:15-2:25 | **Export Report**, press a download button, show the Markdown. | "The report lists file hashes, the calculations that ran, every check, what is still unverified, and the edits made." |
| 2:25-2:40 | Show the `.kiro` folder in the editor or on GitHub: specs, steering, hooks. Then the test result log. | "Built in Kiro: specs first, steering, a test hook, and property-based tests. The finished app has no AI component. Link to the repo is below." |

## Shots to record

1. Browser at the hosted app (or localhost), window 1600 px wide.
2. Editor showing `.kiro/specs/researchforge/requirements.md` and the `.kiro/` tree.
3. `docs/logs/pytest_latest.json` with the pass count.

## Do not say

"first", "only", "proves", "validates the science", "AI-powered". Do not show private reference material or the local environment logs.
