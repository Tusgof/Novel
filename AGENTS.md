# Novel

Translate web novels into Thai and serve verified Markdown through MoonRead.
Start with [setup](README.md). From the repository root run `python scripts/verify.py` before committing.
For reader changes also run `python scripts/verify.py --reader` (local build and Playwright).
Content alone may go directly to `main` once verify passes. Code, CI, rules or mixed changes require a PR and owner approval before merge. Never self-approve.
This does not authorize publication, including pushes that trigger deployment.

## Find the right inputs

- `novel_engine/` is the shared Python engine. Use `novel-pipeline --config "<Novel>/.system/config.yaml" preflight` before a run. Never infer a novel from the current directory or a helper.
- Each novel owns its `.system/` config, provider routes and voice, profiles, glossary, raw source, run artifacts, output and evidence. Never borrow a sibling's terms or fallback route.
- `00_Config/novel_registry.json` defines intended reader ranges; `MoonRead/content/generated/` is the checked-in build input. Neither proves live publication.
- Run `python scripts/workspace_health.py status` for targets, local files and snapshot; `quality` for reader incidents; `reports --query <scope>` for evidence. Missing local files mean unknown, not zero. Check actual status for unregistered or private deliveries too.
- See `docs/architecture.md` for boundaries and known source/audit limits, `docs/operator-guide.md` for operator steps, and `.agents/skills/novel-verify/references/features/README.md` for scoped commands.

## Authority and safety

- Check Git first. Preserve other work, including untracked and ignored files. Never reset, stash, restore, delete or hide another person's edits. Keep experiments separate from production.
- Only the owner's explicit current scope authorizes external operations, new source access, provider use, credentials, spending, production writes, deletion, rerouting, public or private delivery and publishing. Stop on ambiguity. Prior runs, technical access and signed-in sessions are not permission.
- Confirm approved account, resource, quota and cap before use. Keep Extra Usage off; no top-ups, paid substitutes, privacy changes or unapproved automation. Stop if allowance or route is uncertain. Record true account, usage and source provenance.
- Never read secret files. Keep credentials and private data outside Git, logs, prompts, screenshots, evidence and handoffs. Use variable names only. Stop on exposure and ask the owner to revoke affected secrets. Require a pre-publication scan before visibility changes. Use repository identity and relative paths.
- Isolate browser profiles and verify the actual connection and target. Require explicit bounds for OAuth, signed-in prompt bypass or remote control; use a private tunnel by default and never log a control URL. Check uncertain results before retrying a write.
- For authorized delegation follow `HERDR_WORKER_PROTOCOL.md` and `.opencode/agents/novel-worker.md`. Keep phases, chapter range, write paths and budget bounded. Workers cannot delegate, approve, change routes, relax checks, commit or publish. The Inspector verifies evidence and accepts within owner scope.

## Translation and release

1. Verify source identity and sequence, preflight and approved range. Use dry runs where available. Do not overwrite `03_Raw/`, mix experiments with `04_Work/` production, or rewrite the append-only `06_Logs/run_ledger.jsonl`.
2. Apply approved terms to a source copy, translate blocks, refine with the novel's voice, QA against original source, format locally, then check the staged chapter. Harvested terms remain proposals until reviewed.
3. Run `scripts/check_output_quality_guardrails.py` and blocking `scripts/sentinel_quality_report.py` for the exact scope. Never force acceptance. Missing source is unverified. Provider QA and green checks alone cannot prove meaning or completeness.
4. Quarantine local failures, including truncation, runaway repeats, missing content or blocking findings. Preserve evidence and prior `05_Output/`; recover from the earliest broken stage per `.agents/skills/novel-translation-repair/SKILL.md`. Continue only healthy chapters within scope. Stop globally for manual prompts, exhausted routes, missing source scope, expansion or security problems.
5. Confirm current status, explain every failure and quarantine, and exclude unresolved chapters from promotion and publication. After batches, broad repairs or reader releases inspect at least five chapters (all if fewer): first, last, early/late middle and an incident case if available. Check title, opening, middle, ending, density, dialogue/thoughts, glossary, names, pronouns and omissions against source.
6. Fix recurring causes across the authorized range, add regression coverage and record prevention. Keep research and reports as evidence; curate conclusions rather than committing generated retries.
7. Only for approved publication, regenerate the scoped snapshot from accepted output, check translator labels and run the MoonRead publication checks including Sentinel, lint, build and smoke. Never publish unrelated local chapters. Confirm actual live state before claiming release.
8. Record verified publication cohorts and reader reports in `00_Config/quality_incidents.json` with evidence. Count one incident per report per ten distinct first-published chapters, not rerenders. Partial historical data gives a lower bound, not proof of improvement.
