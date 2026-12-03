# Auditing a claim with Kiro: what I built for Kiroween 2026

*This post is written as part of the Kiroween 2026 hackathon. [Publish on a third-party blog platform during the submission period and add the URL to the Devpost form.]*

## The problem

A research result can be wrong while every number on the page looks fine. The unit of Young's modulus is labelled MPa when the value is in GPa. The length in the parameter table is 0.25 m while the data log says 300 mm. A data file was edited after somebody reviewed it. The model assumes a clamped beam and the test used simple supports. Each of these is easy to check once. Checking all of them for every claim is tedious, so people skip it.

## What I built

ResearchForge loads a small project (claims, evidence, datasets, equations, parameters, boundary conditions, figures), runs 29 consistency rules, and gives each one a status: `PASS`, `WARNING`, `FAIL` or `NOT_VERIFIED`. It recomputes the numbers with units, draws the data and the residuals, lets you correct an input and recompute, and exports a report with file hashes.

It is a local Streamlit app with no login and no API key. The demo data are synthetic: a cantilever beam that behaves as a linear spring, with a clean version and a version with planted defects.

## The chimera

The Frankenstein category asks for technologies that were not meant to share a body. Here they are:

- Pint for dimensions, inside a whitelist evaluator that parses user formulas without `eval`
- NumPy and SciPy for recomputation
- SHA-256 pinning and a NetworkX evidence graph for provenance
- Plotly plots whose points carry their data row and file hash
- Hypothesis tests that attack the same rules the app enforces

None of these ideas is new. Pint, notebook testing tools, DataLad and Code Ocean each do a part of this well. In the tools I compared, I did not find one that links claims to evidence, checks units and boundary conditions, recomputes, and shows the result in one pass. That is the whole claim. I do not claim it is the first of its kind.

## Building it with Kiro

I wrote the specs first: requirements in EARS form, a design with eleven correctness properties, and a task list. Three steering files fixed the product rules, for example that a PASS never means "proven", and that user input never reaches `eval`.

The design properties turned into Hypothesis tests almost line by line. One example: "changing any single byte of a pinned data file fails the hash check" is a property over file position and byte value, and it runs against the real audit.

Three things surprised me.

First, the IDE terminal returned unreliable exit codes for most commands. The commands ran, but I could not trust their output. I wrote a small script for every action, made each script write its result to a log file, and read the file. It made the whole workflow more reproducible than it would have been otherwise.

Second, a review of my first test run found that a status I had treated as one thing was two. The verification of a claim (do the numbers agree?) can pass while the claim fails (the data were taken under a different boundary condition). I wrote that distinction into the design document and added a test for it.

Third, that distinction had not reached the screen. After I froze a first release candidate, other AI agents reviewed it: twelve reference test cases came from private research material, and Gemini ran them and reviewed the candidate independently. They found that the Numerical Verification page showed a plain green PASS next to a claim that was still failing, that a parameter written as NaN passed a comparison silently, that one blank cell hid an out-of-range load in the same file, and that a malformed equation crashed the audit. A third agent (ZCode) fixed these four defects and wrote 171 regression tests for them. The page now shows three labelled statuses: the numerical check, the status of the claim, and the overall audit status. I learned that separating two concepts in the design is not enough; every place that shows one has to show the other.

## A worked example

In the conflict demo, claim 1 says the measured tip deflection follows `delta = F L^3 / (3 E I)` within 5 %. The audit reports a normalised RMSE of 682, the prediction is a constant factor of the data, and the tool says to look at a parameter or a unit prefix. Two causes are planted: the modulus is labelled MPa instead of GPa, and the length is 0.25 m where the data log says 300 mm. After the two corrections, the normalised RMSE is 0.0088. The claim still fails because the dataset is linked to simply-supported conditions, and because one of its evidence records shares an ID with another. Fixing the link and giving the record its own ID turns the claim to PASS. Each step recomputes everything.

## Limits

The tool checks consistency, not truth. It does not read papers or extract claims from text. Claims are structured records. It handles one independent variable per verification, has four built-in formulas, and draws one data file per figure. The finished app contains no AI model. AI was used to develop and review it (Kiro for development, Gemini and ZCode for review and fixes; the reference test cases came from private research material).

## Links

Repository: <https://github.com/Zicheng-Yang/ResearchForge>. Demo: <https://researchforge-science.streamlit.app/>. Video: <https://youtu.be/COyqYZXBwJg>.
