---
name: novel-translation-repair
description: Use after a Lean run quarantines a chapter to find the cause from the run's evidence, fix that cause within the worker's bounded order, re-run the chapter, and pass the quality gates without force-accepting or changing system policy.
---

# Novel Translation Repair

This is a Worker skill for the post-QA part of a bounded Lean translation run. The Worker owns routine recovery of a quarantined chapter from diagnosis through verification. The Inspector owns architecture, provider routing, policy, scope, and final acceptance.

## Contract

- Work only inside the exact run, novel, chapter, and paths authorized by the HERDR order.
- Treat QA feedback as evidence to investigate, not as text to copy into the translation.
- Preserve the original source and the run's evidence under `<Novel>/04_Work/_lean_runs/<run-id>/`. Never force-accept, weaken a gate, publish, or change a provider route.
- Do not edit `AGENTS.md`, architecture, operator guides, or shared policy files.
- If another worker owns a path, a provider is failing globally, or the scope is ambiguous, preserve evidence and return `blocked`.

## Workflow

### 1. Freeze the incident

Check the owned provider and pipeline processes, the run's `status`, the quarantined chapters in `lean_run_report.json`, and the latest file timestamps. Do not start a second run over the same paths. Record the exact chapter, the finding, the stage that reported it, and the run ID before editing anything.

Completion: the failure is isolated and no concurrent writer will be overwritten.

### 2. Read the evidence chain

Inspect, in order, the source, glossary projection, literal checkpoint, refined checkpoint, QA checkpoint, formatted checkpoint, staged candidate, and the chapter's `chapter_result.json`. Compare hashes and timestamps, not filenames alone. Read the relevant source passage and the QA feedback together.

Completion: the first stage that went wrong is identified with source-backed evidence.

### 3. Classify and choose the smallest repair

| Evidence | Repair |
|:--|:--|
| Provider timeout, quota/429, empty output, auth, or launch failure | Preserve traces and return `blocked`; only the already configured fallback chain may be used. No route change, no blind retry |
| Missing, stale, or wrong raw source or title file | Stop and return `blocked` unless the order explicitly authorizes source or title repair |
| An approved glossary term is wrong or missing | Correct only the authorized novel's glossary note, then re-run the chapter |
| Literal omission, truncation, mojibake, or source-script leakage | Re-run the chapter; if it repeats, report the passage and the literal checkpoint |
| Refinement changes meaning, speaker, name, pronoun, joke, or drops content | Sharpen the novel's voice file only where the evidence supports it and the order allows it, then re-run the chapter |
| Known, deterministic, source-backed spelling or variant defect | Add the variant to the glossary note's rejected variants, or use the existing repair rule for that novel |
| Formatting or Markdown-only defect | Re-run the chapter; local formatting uses no model. Do not rewrite prose |
| QA false positive or disagreement | Let the configured fallback judge decide; require source and Thai evidence |

Never patch a final Markdown file to hide an omission, truncation, semantic drift, or glossary loss. A final-output-only repair is allowed only for a narrow deterministic formatting or approved variant fix and must leave a traceable reason.

### 4. Execute one bounded repair

The engine re-runs whole chapters; it has no command that re-runs one block or one stage. Choose one:

- `lean-run --chapters <chapter> --run-id <same id> --resume` reuses every checkpoint whose inputs are unchanged and judges a failed QA again. The inputs are the source, the whole glossary, the voice file, the prompts, and the novel's `config.yaml`, `providers.yaml`, `style_profiles.yaml` and `RESEARCH_PROFILE.yaml`, so an edit to any of them makes the chapter translate again from the literal stage.
- `lean-run --chapters <chapter> --run-id <new id>` translates the chapter from the start. It does not look for an earlier result.

Both forms promote every passing chapter in scope again and replace its file in `05_Output/`, hand edits included; the `resume` command covers the run's whole original scope, so prefer `lean-run --chapters <chapter>`. Keep the original run folder. Do not re-run a whole batch when one chapter is affected.

Each retry must change the diagnosis or an input. Do not repeat an identical failed attempt. Use at most two targeted repair cycles per chapter unless the HERDR order explicitly grants a larger repair budget.

Completion: a new candidate exists and the new run's `lean_run_report.json` records the chapter's result.

### 5. Verify before returning

For the repaired chapter, run:

1. QA again against the original source.
2. The configured output guardrails for the touched scope.
3. Blocking Sentinel for the touched scope.
4. The relevant source-parity and artifact-integrity checks.

Confirm no quarantined chapter in scope, no unresolved manual action, no scope expansion, no provider/meta leakage, no CJK leakage, no truncation, and no rejected glossary variant. If the same defect appears in another chapter in the authorized range, report it and apply the same narrow repair only when evidence proves the pattern is shared.

Completion: the latest status and all required gates pass, or the chapter is quarantined with a concrete blocker.

### 6. Return a worker report

Return the exact run/chapter scope, root cause, the first stage that went wrong, files changed, commands and exit codes, repair cycles used, QA/guardrail/Sentinel results, remaining blockers, and next action. Report `complete` only when the repaired artifact is accepted by the normal gates. Report `blocked` for provider failure, manual input, missing source, scope conflict, or an unresolved QA/Sentinel failure.

## Efficiency rules

- Prefer `--resume` when the inputs are unchanged; do not spend provider calls on stages whose checkpoints are still valid.
- Prefer deterministic, idempotent, source-backed repairs over another unconstrained rewrite.
- Keep QA as a judge: it reports the discrepancy; the repair stage changes the translation.
- Treat a successful fallback as a provider incident that must remain visible in metadata; it does not erase the failure.
- If a recurring pattern needs a shared guardrail, record a prevention proposal for the Inspector instead of editing system architecture from the Worker.
