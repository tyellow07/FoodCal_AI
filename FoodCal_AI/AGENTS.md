# FoodCal AI agent instructions

Scope: this directory only. Read README.md, HANDOFF.md and INTEGRATION_REPORT.md before changes. Run commands from FoodCal_AI, not the team repository root. Preserve other teammates' files and existing changes. Inspect branch and git status before editing; the original handoff branch was feature/foodcal-ai-handoff and later work uses tyellow-* feature branches. On macOS/Linux there may be no `python` on PATH: use `.venv/bin/python`.

## Evidence boundary

Recipe candidates may explain hidden calories, but are not visual proof. Do not infer visible ingredients from dish labels, turn recipe quantities into photo grams, promote mocks or AI drafts to ground truth, invent approvals, or fill unavailable calories. Keep uncertainty, provenance, test_only/review_only and independent human review explicit. Portion and nutrition estimation are unfinished.

## Data and sharing

Do not commit data/, runs/, work/, outputs/, models/, weights/, images, private manifests, annotation revisions, model replies, TFDA snapshots, credentials, environments or agent sessions. Do not copy the original project's .git or local audit directories. Only reviewed code, synthetic fixtures, settings and sanitized documentation may enter this subtree. Extend the exact .gitignore allowlist only after review; never force-add ignored evidence. Do not grant a new open-source license or assume external data/model rights.

## Validation

Run `python -B -m unittest discover -s tests -v` and `python -B -m src.pipeline.diagnostic_demo`. For annotation changes run the annotation modules listed in HANDOFF.md. Use synthetic temporary images/workspaces for tests. Report pass/fail/error/skip counts and skip reasons separately. Missing private evidence is not a passing test; do not fabricate replacement evidence or silently relax validators. Optional Streamlit and Tk tests require their respective runtimes.

## Working rules

Preserve append-only revisions and hashes; do not rewrite existing annotations or automatically accept AI candidates. AI proposal import does not execute a model. No training, automatic downloads, live model calls, Commit, Push, Merge or Force Push without an explicit new user instruction. Do not modify the original project or delete local backups. Keep handoff documentation aligned with actual code and observed tests, not historical success claims.

## Three-view accuracy tuning & scope guardrails

For any task testing or improving three-angle (top + oblique + eye-level profile) volume or calorie estimation, follow `../.agents/skills/three-view-volume-tuning/SKILL.md` and `docs/three_view_volume_accuracy_v1.md`:

- **No extraneous edits**: stay within `src/portion/`, `src/detection/gemini_vision.py`, pure wiring in `src/ui/portions.py` / `src/ui/adapter.py`, `src/evaluation/`, `tools/`, `tests/`, and Git-ignored `work/three_view_eval/`. Do NOT modify UI layout/CSS/translations (`src/ui/app.py`, `theme.py`, `messages.py`, `i18n.py`), `promo-video/`, strict `photo_energy_estimate` contracts, or install heavy ML dependencies/weights unless explicitly asked.
- **No cheating or hardcoding**: never branch on test filenames, meal IDs, image hashes, pixel dimensions, or specific test dish overrides; never use unjustified magic multipliers; never ask Gemini to predict grams, mL, or kcal directly; never fabricate or alter ground truth; never weaken tests or drop failing meals as `unavailable`.
- **Generalization & caching**: cache masked-card Gemini outputs under `work/three_view_eval/cache/` (never send unmasked cards), separate `dev` and `holdout` (or LOO with explicit small-N caveat), verify zero regression on synthetic benchmarks and all unit tests, and log every iteration in `work/three_view_eval/experiment_log.md`.

