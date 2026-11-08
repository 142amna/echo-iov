# IMPLEMENTATION_ROADMAP.md — how we build ECHO-IoV in the time we have

**Status:** v0.2, Saturday 7 Nov 2026. Decisions and working defaults are in `PROJECT_STATUS.md` §4.
**Deadline (decided by the team, DEC-02 closed): Sunday 22 Nov 2026.** That leaves **15 days**, so this plan is tighter than Master Plan V2's original calendar. Internal completion target: **Fri 20 Nov**; 21–22 Nov are for checks and submission only.

---

## 1. Principles for a mixed-experience team
- **Small steps that run.** Every milestone ends with something you can run and a test that passes.
- **Understand before you type.** For each component the owner first reads the relevant section of `FINAL_ARCHITECTURE.md`, then explains it in their own words to a teammate (5 minutes). Then code.
- **Pairing beats solo struggling.** Pair on the first 30–60 minutes of each new task (screen share). Suggested pairs follow the cross-review pairs: A↔C, B↔D.
- **Every member writes and tests some code**, and every member can explain the whole workflow (assignment requirement).
- **If you are stuck for more than 45 minutes**, post the exact error in the team chat. Do not silently lose a day.

## 2. Member workstreams (names → A–D assignment is DEC-12)

| Member | Owns | First "easy win" (day 1) | Later stretch |
|---|---|---|---|
| **A** Data & evidence | loader, splits, leakage guard, evidence store, derived features, tool backend, RDF export | Read one JSONL line in Python and print its keys | evidence store with IDs and missing handling |
| **B** Agents | Ollama client, prompts, Phase A/B protocol, claim parsing | Run one prompt on Ollama and get valid JSON | request-then-claim loop, challenge turn |
| **C** Rules & decisions | rule engine, threshold calibration, verifier, coordinator | Compute `wd_loss_ratio` for 20 train cases by hand | full rule catalog + verifier + coordinator tests |
| **D** Integration & evaluation | `schemas.py`, pipeline, traces, baselines B0/B1(/B2), metrics, experiment runner, README | Create repo skeleton + `pytest` smoke test | experiment runner with repetitions |

Cross-reviews (from Master Plan V2): A reviews C's rule-to-field mapping; B reviews D's single-agent baseline and logs; C reviews B's claim/challenge schemas; D reviews A's data processing and the full pipeline.

## 3. Milestones

Dates are targets. "Done when" = demonstrable + tests passing.

| ID | Dates | Goal | Owner (support) | Deliverables | Tests / done when |
|---|---|---|---|---|---|
| **M0** | Sat 7 – Sun 8 Nov | **Setup & approvals** | D (all) | Repo created with skeleton and `.gitignore`; everyone can clone, create the venv, run `pytest`; dataset placed in `data/raw/`; docs from this handoff committed to `docs/`; decisions DEC-01…14 answered or scheduled; Ollama installed on each machine that will run models; model smoke test (B): valid JSON from 2 candidate models, seconds/call noted | `pytest` runs green on all 4 machines; `scripts/ollama_smoke_test.py` prints valid JSON |
| **M1** | Sun 8 – Mon 9 Nov | **Contracts + safe data** | A, D (B, C review) | `schemas.py` (Pydantic) matching `TEAM_INTERFACES.md`; loader reading all JSONL files; scoring/agent split; opaque case IDs; leakage guard; split files in `data/splits/` | `test_data.py` (counts per file match `DATASET_SCHEMA.md` §1), `test_leakage.py` (§14 of interfaces) pass |
| **M2** | Mon 9 – Tue 10 Nov | **Evidence store + derived features** | A (C) | EvidenceRecords incl. missing handling; derived features; manifest; `get_evidence_group` backend | tests: missing key → `availability: missing` (never 0); `wd_received=0` → `zero_denominator`; derived values match hand calculation on 5 cases |
| **M3** | Tue 10 – Wed 11 Nov | **Vertical slice v0** (see §5) | D (A, B, C) | One validation case end-to-end with **hand-written stub claims** → verifier → coordinator → trace file | `scripts/run_sample_case.py` outputs a trace and a diagnosis; test_pipeline passes |
| **M4** | Tue 10 – Thu 12 Nov | **Rule engine + thresholds** | C (A) | R-F1…R-M3 implemented; `calibrate_thresholds.py` writes `config/thresholds.yaml` from **train**; B0 baseline | each rule has positive, negative and `not_evaluable` tests; B0 runs on validation and prints false accusations as `x/y` |
| **M5** | Wed 11 – Fri 13 Nov | **Verifier + coordinator + B2** | C (D) | V1–V8 checks, challenge resolver, decision table D0–D6, rules-only comparator B2 (DEC-07) | unit tests: fabricated evidence ID → rejected; strength above cap → downgraded; missing evidence → unevaluable; each coordinator row has a test; B2 runs on all validation |
| **M6** | Thu 12 – Sat 14 Nov | **Three agents with Ollama (Phase A)** | B (A, C) | Prompts, JSON-schema output, request-then-claim loop, tool dispatcher with allowlist and budget, retry/timeouts, failure codes | 10 dev cases: ≥ 90 % valid JSON after retry (target, adjust after pilot); a denied tool call is logged; an invalid-JSON mock produces `execution_failed`, not a diagnosis |
| **M7** | Fri 13 – Sun 15 Nov | **FULL, A1, B1 + reliability** | B, D | Phase B challenge turn; A1 flag; B1 single agent; trace/prediction records; budgets enforced | integration test on 20 validation cases for FULL, A1, B1; all counts logged; kill-Ollama test → `model_unavailable` |
| **M8** | Sun 15 – Mon 16 Nov | **Development evaluation + freeze** | D (all) | Run FULL/A1/B1/B0/B2 on the dev subset; tune θ/coordinator **on validation only**; choose model and sample size N (budget rule); create test-subsample ID files; `protocol.yaml` finished; **git tag `frozen-v1`** | metrics script reproduces confusion matrices; a written freeze checklist signed in chat |
| **M9** | Tue 17 – Thu 19 Nov | **Final test runs** | D (B ops) | B0/B2/B0b on full `medium_test` and `case_heldout`; B1/FULL/A1 × 3 repetitions on subsamples (N = 100 per test file by default, DEC-09); all traces and predictions saved | no code or prompt changes after freeze; run log lists every command |
| **M10** | Tue 17 – Sat 21 Nov | **Analysis, report, demo** (parallel with M9) | all | metrics tables, per-scenario breakdowns, 3 case studies, report sections by ownership, slides, demo script, README tested on a clean clone, contribution statement, AI-use disclosure | a teammate other than the author reproduces one sample diagnosis from the README |
| Buffer | Sat 21 – Sun 22 Nov | final checks, submit on Sun 22 | all | — | — |

### If we fall behind (cut in this order; protect everything above the line)
Must keep: working pipeline, leakage tests, B0, B1, FULL, A1, ≥ 3 repetitions, verifier + coordinator, failure accounting, 3 case studies.
Cut first → last: (1) RDF export; (2) B0b; (3) `hard_stress` report; (4) test subsample N 100 → 60; (5) B2 only if C has no time (keep as integration test if possible); (6) tool `evaluate_rule` (keep `get_evidence_group`). Do not cut the third outcome, the non-agentic baseline, the ablation, the agent tool decision or the reliability safeguards.

## 4. Dependencies — what to ask teammates for

| You need… | From | By |
|---|---|---|
| `schemas.py` and enums | D | M1 |
| AgentCase + EvidenceRecords for dev cases (a small JSON file) | A | M2 (A can share 5 sample files at M1) |
| `RuleResult` function signature `evaluate_rule(case, rule_id)` | C | M4 (C posts the signature at M2 so B can stub) |
| Agent turn outputs (a few real examples) | B | M6 (B posts mock examples at M3 so C can write verifier tests) |
| Thresholds file | C | M4 |
| Trace logger hooks (`log_event(...)`) | D | M3 |
| Ollama model tag and timing | B | M0 |
Rule of thumb: **post your interface (function name + inputs + outputs + one example) before you post your implementation.** Others can then work against stubs.

## 5. First working prototype ("vertical slice v0", M3)

**What it does:** takes **one real validation case** and pushes it through every stage, but uses **hand-written claims** instead of the LLM, so nothing depends on Ollama yet.

```
JSONL line → loader → (AgentCase, ScoringRecord) → evidence store (IDs, derived)
→ 2 rules (R-F1, R-B1) → hand-written Claim JSON → verifier → coordinator
→ CoordinatorResult → trace file → scorer compares to the hidden label
```
**What it demonstrates (and why it is the right first target):**
1. Labels are separated from evidence, with a passing leakage test.
2. Missing evidence stays missing.
3. A claim citing a fake evidence ID is rejected by Python.
4. A diagnosis is produced with evidence references and a trace.
5. All four members' code meets at the agreed interfaces; this is where mismatches show up while they are cheap to fix.
After M3, swapping the hand-written claim for an Ollama call (M6) changes one function, not the system.

## 6. Repository structure [R]

```
echo-iov/
├── README.md                     # install, data placement, commands, runtime, limitations (D)
├── pyproject.toml                # pytest settings (pythonpath = src); no packaging needed
├── requirements.txt              # runtime deps (pinned at freeze)
├── requirements-dev.txt          # pytest etc.
├── .gitignore                    # .venv, __pycache__, data/raw, data/processed, .env, *.pyc
├── docs/
│   ├── PROJECT_STATUS.md  FINAL_ARCHITECTURE.md  DATASET_SCHEMA.md
│   ├── IMPLEMENTATION_ROADMAP.md  TEAM_INTERFACES.md
│   ├── decisions/                # one short note per approved decision (DEC-xx.md)
│   └── AI_USE_LOG.md             # disclosure of AI assistance (assignment requirement)
├── config/                       # protocol.yaml, thresholds.yaml, budgets.yaml, model.yaml, rules.yaml
├── data/
│   ├── README.md                 # "place the ZIP contents in data/raw/Monitoring-Dataset/"
│   ├── raw/                      # NOT committed (restricted dataset)
│   ├── processed/                # NOT committed (agent cases, scoring files)
│   └── splits/                   # committed: lists of case_ids only (no evidence values)
├── ontology/echo.ttl             # optional, last
├── prompts/                      # faa.txt  bnca.txt  mfaa.txt  single_agent.txt  (B)
├── src/echo_iov/
│   ├── schemas.py                # D — Pydantic models = TEAM_INTERFACES.md
│   ├── data/        loader.py  split.py  leakage_guard.py            # A
│   ├── evidence/    store.py  derived.py  tools.py  rdf_export.py    # A
│   ├── rules/       catalog.py  engine.py                            # C
│   ├── agents/      llm_client.py  roles.py  workflow.py             # B
│   ├── verifier.py  coordinator.py                                   # C
│   ├── pipeline.py  baselines.py  tracing.py                         # D
├── evaluation/      calibrate_thresholds.py  run_experiments.py  metrics.py  analysis.py
├── scripts/         audit_dataset.py  make_splits.py  ollama_smoke_test.py  run_sample_case.py
├── tests/           test_smoke.py  test_data.py  test_leakage.py  test_evidence.py
│                    test_rules.py  test_verifier.py  test_coordinator.py  test_agents_mock.py  test_pipeline.py
├── results/         predictions/  traces/  tables/  figures/         # final runs only
├── reports/         final_report/
└── slides/
```
**Organization rules**
- Code that others import lives in `src/echo_iov/`; one-off commands live in `scripts/` or `evaluation/`.
- Everything configurable (thresholds, budgets, model tag) lives in `config/`, never hard-coded.
- Each module has a matching test file. A pull request without a test for new logic is not merged (exception: prompts).
- `results/` holds only runs we cite in the report. Scratch outputs go in a git-ignored `scratch/`.
- **Traces contain evidence values from a restricted dataset.** The assignment asks for saved traces *and* forbids redistributing restricted data → ask the instructor before committing them (DEC-03). Until answered, traces stay local or in a private repo.

## 7. Working together on GitHub

**One-time (D, with the repo admin):** create the repo (private); add all four as collaborators; set the default branch `main`; turn on branch protection: *require a pull request before merging*, *require 1 approval*; add `.gitignore` before anything else; add the docs.

**Rules**
1. `main` always works (tests pass). Nobody pushes directly to `main`.
2. One branch per task, named `feat/<member>-<topic>`, e.g. `feat/a-loader`, `fix/c-rule-b3`.
3. Small pull requests (aim < 300 changed lines), reviewed by the assigned reviewer within 24 h.
4. Squash-and-merge, so `main` has one tidy commit per task.
5. Commit messages: `A: add loader for JSONL files` (member letter + what).
6. Never commit: dataset, processed data, `.venv`, `.env`, API keys, large outputs.

**Daily routine (copy this)**
```powershell
git switch main                 # go to main
git pull                        # get teammates' merged work
git switch feat/a-loader        # your branch (first time: git switch -c feat/a-loader)
git merge main                  # bring main's changes into your branch
# ... work, run pytest ...
git status                      # see what changed
git add src/echo_iov/data/loader.py tests/test_data.py   # add specific files
git commit -m "A: add loader for JSONL files"
git push -u origin feat/a-loader   # first push; later just: git push
# then open a Pull Request on github.com, assign your reviewer
```
**Avoiding conflicts**
- **Directory ownership:** edit only your own folders (see §6 comments). If you need a change in someone else's file, ask them or open a small PR they review.
- `schemas.py` and the interface docs change only through the change process in `TEAM_INTERFACES.md` §16.
- Never reformat or "tidy" a file you do not own.
- Merge `main` into your branch every day; short-lived branches rarely conflict.
- If a conflict appears (VS Code shows "Accept Current / Incoming / Both"): stop, do not guess; screen-share with the file's owner and resolve together, then run `pytest` before committing.
- Use GitHub Issues as the task list (one issue per milestone item, labelled A/B/C/D). Update `PROJECT_STATUS.md` at the end of each day (D keeps it, anyone may propose edits by PR).

**Freeze:** after M8, create the tag `frozen-v1` (`git tag frozen-v1; git push origin frozen-v1`). Result files record the git hash they were produced with.

## 8. Which tool for which job

| Stage | Tool | What you do there |
|---|---|---|
| Understand a concept, design a component, review a plan | **Claude Project** | Ask for explanation first, then for code. Keep the five docs uploaded as project knowledge. When a decision changes, upload the new version. |
| Write/edit code | **VS Code** | Create the file in the right folder, paste/adapt code, read it line by line. Claude cannot see your repo unless you paste/upload files, so always tell it the file path and paste the current code. |
| Run code and tests | **VS Code terminal (PowerShell)** | Activate the venv, run `pytest`, run scripts. Copy the **exact** output or error. |
| Debug | **Claude Project** | Paste: file path, the relevant code, the full error text, what you expected. Ask "explain the error, then suggest a fix". Apply, re-run. |
| Check LLM behaviour | **Terminal + Ollama** | `ollama run <model>`; Python scripts calling Ollama. |
| Share and review | **GitHub** | Push branch, open PR, review a teammate's PR, merge. |
| Plan and track | **GitHub Issues + `PROJECT_STATUS.md`** | Tick off milestones; record decisions. |
| Report and demo | **Claude Project + Word/Docs + PowerPoint** | Draft your own section, ask Claude to critique (not write) it, and log AI use. |

**The loop:** *ask Claude to explain → write/adapt in VS Code → run in terminal → read output → paste exact error back to Claude if needed → tests green → commit → push → PR.*
**Academic integrity:** each member must be able to explain their code. Record AI assistance in `docs/AI_USE_LOG.md` (date, member, what for) because the assignment requires disclosure.

## 9. Beginner setup — Windows + VS Code

**Install (once, per machine)** — use the official installers if `winget` is not available.
1. Python **3.11** (python.org → check "Add python.exe to PATH") — or `winget install -e --id Python.Python.3.11`.
2. Git for Windows (git-scm.com) — or `winget install -e --id Git.Git`.
3. VS Code (code.visualstudio.com) + extensions: **Python**, **Pylance**, **GitHub Pull Requests**, optionally **GitLens**.
4. Ollama for Windows (ollama.com/download). Machines without a usable GPU can still run small models slowly; see risk R3.
5. Sign in to GitHub in VS Code, or configure Git once:
```powershell
git config --global user.name "Your Name"
git config --global user.email "you@example.com"
```

**Get the project**
```powershell
cd C:\Users\<you>\Documents          # any folder without spaces is best
git clone <REPO_URL>                  # URL from the repo admin — see "Information I need"
cd echo-iov
code .                                # opens VS Code here
```

**Create the Python environment** (a *virtual environment* is a private folder of Python packages for this project only)
```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1          # prompt now starts with (.venv)
python -m pip install --upgrade pip
pip install -r requirements.txt -r requirements-dev.txt
```
- If PowerShell says "running scripts is disabled": `Set-ExecutionPolicy -Scope CurrentUser -ExecutionPolicy RemoteSigned`, then reactivate.
- In VS Code: `Ctrl+Shift+P` → "Python: Select Interpreter" → choose `.venv`.

**Proposed `requirements.txt`** (versions pinned at freeze with `pip freeze`): `pydantic>=2`, `pandas`, `numpy`, `pyyaml`, `ollama`, `rdflib`, `scikit-learn`. **`requirements-dev.txt`:** `pytest`.

**Place the dataset:** unzip so the files are in `data/raw/Monitoring-Dataset/` (e.g. `data/raw/Monitoring-Dataset/medium_train_sft.jsonl`). Git ignores this folder.

**Run the first test**
```powershell
pytest -q
```
Expected after M0 (one smoke test that only imports the package): `1 passed`. Expected output before any test exists: `no tests ran`.
**Check Ollama**
```powershell
ollama --version
ollama pull <model-tag>               # tag chosen in M0 after checking `ollama.com/library`
ollama run <model-tag> "Reply with the JSON {\"ok\": true}"
```
**Common errors**
| Symptom | Likely cause | Fix |
|---|---|---|
| `'py' is not recognized` | Python launcher not installed | reinstall Python with the launcher option, or use `python` |
| `ModuleNotFoundError: echo_iov` | wrong folder or `pythonpath` missing | run from repo root; `pyproject.toml` must set `pythonpath = ["src"]` |
| `(.venv)` not shown | venv not activated | run the Activate command |
| Ollama connection refused | Ollama app not running | start Ollama from the Start menu, then retry |
| Push rejected | branch behind or protected `main` | `git pull`; push your feature branch, not `main` |

## 10. Testing checkpoints (must pass before the next milestone starts)
1. **M1:** leakage guard blocks every forbidden key/value; counts match schema doc.
2. **M2:** no missing value ever becomes 0/false.
3. **M3:** one case end-to-end; fabricated evidence ID rejected.
4. **M5:** each coordinator row D0–D6 has a test; `not_evaluable` ≠ excluded.
5. **M6:** invalid-JSON and timeout mocks → `execution_failed`; no confident diagnosis.
6. **M7:** call/tool/retry counts equal the trace counts; budget exceeded → `budget_exceeded`.
7. **M8 (freeze):** a clean clone reproduces the dev-set confusion matrix for B0 and B2 exactly.

## 11. Main technical risks

| # | Risk | Mitigation |
|---|---|---|
| R1 | Time: 15 days | strict milestone cut order (§3); daily status update |
| R2 | Local LLM returns invalid JSON or is too slow | schema-constrained output, 1 retry, small model option, sample size by budget rule, pilot at M0 |
| R3 | Team machines lack GPU/RAM | measure at M0; run heavy jobs on the strongest machine(s); split runs by seed across machines |
| R4 | Unseen scenarios in `case_heldout` lower scores | report honestly; analyse by scenario; do not tune on test |
| R5 | Queue/mobility meaning uncertain | DEC-13 question to instructor; weak caps; report as limitation |
| R6 | Reputation shortcut inflates results | weak-only use, `use_history` ablation, discuss in report |
| R7 | Interface drift between members | schemas in one file; change process; daily merge of `main` |
| R8 | Beginners blocked by tooling | M0 setup session together; pairing; troubleshooting table above |
| R9 | Test leakage by accident | leakage tests, frozen config, subsample IDs saved before test, no editing after `frozen-v1` |

## 12. Information I need from you about GitHub (I cannot see any repository)
I did not look at, and do not assume anything about, an existing repository. Please send (paste text, not screenshots of code if possible):
1. Whether a repo already exists, its URL (it may stay private), and who is admin.
2. Output of `git ls-files` (or the folder tree) if it exists, so we adapt to it rather than replace it.
3. Whether the dataset or any `.env`/key files were ever committed (we must remove them from history if so).
4. Which Windows version, RAM and GPU each member has, and each member's Python version (`python --version`).
5. Who takes roles A, B, C, D.
6. Your team chat tool, and whether everyone can use branch protection (free private repos on some plans limit it).

## 13. Member A personal plan (data, evidence, leakage guard)

You own the part everything else depends on, so ship small working pieces early and post each interface (function name, inputs, outputs, one example) before the implementation (see §4).

| When | Task | You are done when |
|---|---|---|
| **Sat 7 – Sun 8 Nov** (M0) | 1. Install Python 3.11, Git, VS Code (§9). 2. Create or clone the repo with D. 3. Put the dataset in `data/raw/Monitoring-Dataset/`. 4. Load one line of `medium_train_sft.jsonl`, parse the evidence, print the keys of `raw_sources`. 5. Read `DATASET_SCHEMA.md` §3–§7. | you can print the evidence of one case and say which fields belong to which group |
| **Sun 8 – Mon 9 Nov** (M1) | `src/echo_iov/data/loader.py`: read a JSONL file line by line and split each record into an agent-side raw dict and a ScoringRecord; `case_id = "c_" + sha256(f"{file}|{sample_id}")[:10]`. `leakage_guard.py`: `FORBIDDEN_KEYS` check (`TEAM_INTERFACES.md` §14). `scripts/make_splits.py`: write `data/splits/*.json` with case IDs per file. | `tests/test_data.py` (record counts equal `DATASET_SCHEMA.md` §1) and `tests/test_leakage.py` pass |
| **Mon 9 – Tue 10 Nov** (M2) | `evidence/derived.py` (formulas in `DATASET_SCHEMA.md` §7); `evidence/store.py` (EvidenceRecords, missing handling, manifest); `evidence/tools.py` backend (`get_evidence_group`, `list_evidence`, per-agent allowlist, per-agent budget). Post 5 sample AgentCase JSON files for B and C at the start of M2. | tests: missing key gives `availability: missing`; `wd_received = 0` gives `zero_denominator`; 5 hand-checked derived values match |
| **Tue 10 – Wed 11 Nov** (M3) | Help D assemble vertical slice v0; review D's pipeline. | `run_sample_case.py` prints a diagnosis for one validation case |
| **Wed 11 – Sat 14 Nov** | Support C with read-only threshold exploration on **train**; support B with role views; review C's rule-to-field mapping (your assigned review). | C's rules cite only real field names |
| **Sun 15 – Mon 16 Nov** (M8) | Build the stratified subsample ID files (N = 100 per test file, fixed seed, selection by IDs and labels only) and commit them before any test run. Optional: `rdf_export.py` if on schedule. | `data/splits/test_subsample_*.json` committed and frozen |
| **Tue 17 – Fri 20 Nov** | Dataset and preprocessing report sections; breakdown tables by `generation_case` and evidence availability (with D). | sections drafted; tables reproducible from saved predictions |

**Two beginner tips for day one:** (1) `json.loads(line)` turns one JSONL line into a dictionary, and the evidence is a second JSON string inside `record["messages"][1]["content"]`, so you call `json.loads` twice; (2) keep the label-carrying parts (`record["ground_truth"]`, `record["metadata"]`, `record["messages"][2]`) in a separate variable from your very first line of code, so they can never be passed along by accident.
