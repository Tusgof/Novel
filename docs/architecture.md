# Architecture: Novel Translation Workspace

Current ownership only; historical migrations are in Git and the evidence folders, not this file.

For observed state use `python3 scripts/workspace_health.py status` and the selected run's report, not historical totals.

## 1. Product Boundary

The workspace translates source web novels into Thai and publishes only verified Markdown to MoonRead. It supports several novels, source languages and source adapters, a voice profile per novel, bounded runs that leave evidence, recovery, and quality gates.

The selected novel is always explicit. No command infers a novel from the current directory, a missing config argument, or a provider helper path.

## 2. Two Levels

### Project level

Behaviour that must be safe for every novel lives at the top of the repository:

| Area | Location | Responsibility |
| --- | --- | --- |
| Engine | `novel_engine/` | command line, Lean run, config loading, checkpoints, provider execution, new-novel setup |
| Replay tool | `novel_engine/replay/` | re-runs recorded chapters without a provider and compares the result with a stored reference set |
| Shared prompts | `prompts/lean/` | the prompts every translation uses |
| Shared helpers | `scripts/` | provider helpers, output guardrails, Sentinel, repository check, workspace health |
| OpenCode execution | `scripts/opencode_provider_shim.py`, `.opencode/agents/novel-worker.md` | text-stage transport and the bounded Worker profile; credentials stay outside the repository |
| Registry and shared policy | `00_Config/` | novel registry, quality incidents, language playbooks |
| Reader | `MoonRead/` | generated reader content, pages, publish verification |
| Operation | `AGENTS.md`, `docs/operator-guide.md`, `HERDR_WORKER_PROTOCOL.md` | safety rules, operator commands, bounded handoffs |
| Evidence | `01_Research_Log/`, `07_Reports/` | curated conclusions and cited reports; new Sentinel runs go to ignored `07_Reports/generated/` |

`novel_engine/` is the only engine. It has eight commands: `run`, `lean-run`, `resume`, `status`, `preflight`, `init-novel`, `fetch` and `translate-titles`. The installed command is `novel-pipeline`; `python3 -m novel_engine` takes the same arguments without installing. Rules that belong to one novel are kept in one module, `novel_engine/novel_rules.py`.

`scripts/openrouter_provider_shim.py` stays because some `providers.yaml` files still name it. No stage routes to it.

### Novel level

Each novel folder is an Obsidian vault and a run context:

| Area | Location | Responsibility |
| --- | --- | --- |
| Selection | `<Novel>/.system/config.yaml` | novel ID, source language, source adapter, `pipeline_engine`, batch and block sizes |
| Provider policy | `<Novel>/.system/providers.yaml` | stage routes and fallbacks |
| Voice | `<Novel>/.system/lean_voice.md`, `style_profiles.yaml`, `RESEARCH_PROFILE.yaml`, `NOVEL_PROFILE.yaml` | refinement guidance, genre, tone, source context |
| Title prompts | `<Novel>/prompts/title_literal_translation.md`, `title_refinement.md` | the only prompts read from a novel's own folder |
| Terms | `<Novel>/01_Glossary/`, `02_Database_Views/` | approved terms, aliases, rejected variants |
| Source | `<Novel>/03_Raw/` | fetched source and manifest; the input of translation |
| Run state | `<Novel>/04_Work/` | title files, checkpoints, traces, run reports |
| Product | `<Novel>/05_Output/` | final Thai Markdown only; never used as input |
| Evidence | `<Novel>/07_Reports/` | reports of this novel |

A novel folder holds no code. `03_Raw`, `04_Work`, `05_Output` and `06_Logs` are local data that Git ignores.

Novel-level settings may tune voice, terms, source parsing and known false positives. They may not change shared quality gates, provider safety or the reader's publication policy.

## 3. Context Contract

Every command receives an explicit `--config <Novel>/.system/config.yaml`. The loader derives the novel root from that path and builds every other path from it. `--novel` may confirm the identity but cannot change it.

A provider helper named in `providers.yaml` is looked up in the repository that holds the config file: first `<Novel>/scripts/<helper>`, then the top-level `scripts/<helper>`. A missing helper, or a path that leaves those two places, is an error. No novel keeps its own helper today, so every helper resolves to the top-level `scripts/`. Because the lookup starts from the config file, running the engine from one checkout with a config in another uses the helpers of the config's checkout.

Run IDs are single safe directory names. Checkpoints and traces of a run stay under the selected novel's `04_Work/_lean_runs/<run-id>/`. A resumed run cannot change its chapter scope.

`init-novel` takes provider settings, formatting and batch sizes from the novel named by `--config`. The new novel gets its own voice file and the two title prompts, selects Lean, and does not inherit the other novel's source adapter.

## 4. The Lean Run

All nine registered novels declare `pipeline_engine: lean`. `run --range` and `lean-run --chapters` start the same run; `translate-titles` must have produced the title files first.

```text
explicit novel config
  -> read the raw source and the Thai title file
  -> project approved, chapter-relevant glossary terms into a source copy
  -> literal translation in blocks
  -> assemble the chapter
  -> refine once with the novel's voice
  -> QA against the original source and the refined text
  -> local Markdown formatting (no model)
  -> stage the candidate under 04_Work/_lean_runs/<run-id>/_staged_output
  -> harvest term proposals
  -> output checks and Sentinel on the staged candidate
  -> promote the passing file into 05_Output
```

The original source is the reference for meaning. Harvested terms are proposals; a term takes effect only when the owner creates an approved glossary note.

**One chapter is quarantined and the run continues** when QA fails, a format check fails, the last refinement route leaves an omission placeholder (`[...]`) in the text, or Sentinel reports a blocker or major finding. The quarantined chapter is not written to `05_Output`; the existing file there is left as it was. A run with quarantined chapters ends with status `partial` and exit code 0.

**The whole run stops** with status `blocked` and exit code 2 when a provider fails after its last route (a refinement that every route refuses counts as this), the Thai title file of a chapter with a named title is missing or contradicts an approved term, the source of a chapter is missing, or the term harvest fails on its last route. Chapters staged before the stop still go through Sentinel and promotion.

QA moves to its fallback route when the judge fails the chapter, its answer cannot be used, or its provider fails. The run stops only when the last route's provider fails as well.

Promotion is atomic per file, not across files. A disk error after some files were promoted stops the run and the report names the promoted paths.

**Run evidence** is under `04_Work/_lean_runs/<run-id>/`: `lean_run_report.json`, one folder per chapter with stage checkpoints and `chapter_result.json`, `trace/` with provider requests and answers, and `_staged_output/`.

**Re-running.** A new run ID translates the chapter again and does not look for an earlier result. `--resume` reuses a checkpoint whose inputs are unchanged, except that a failed QA is always judged again. Both forms promote every passing chapter in the run's scope again and replace its file in `05_Output`, hand edits included. The inputs are the source, the whole glossary, the voice file, the prompts, and the novel's `config.yaml`, `providers.yaml`, `style_profiles.yaml` and `RESEARCH_PROFILE.yaml`, so approving one term or editing one line of a config invalidates the checkpoints of every chapter.

## 5. Guardrail Ownership

1. provider response validation: engine
2. chapter QA: engine plus the novel's voice
3. output checks: `scripts/check_output_quality_guardrails.py`
4. glossary coverage: engine plus the novel's glossary
5. Sentinel: `scripts/sentinel_quality_report.py`
6. reader generation and reader checks: `MoonRead/`
7. human spot check: acceptance gate

Fix a recurring defect at the lowest level that catches it safely. Move a novel rule to the project level only when evidence shows it holds across novels with few false positives.

Sentinel grades a missing approved term by the `category` of its glossary note: character, entity, title, system, skill and rank are blockers; organization, location, item, technique and event are major; everything else is minor. Separately, a QA rule fails a chapter when refinement drops an approved term that the literal draft had, whatever its category.

Glossary coverage checks Chinese as well as Latin source terms and explicit rejected variants. A missing source makes the check unverified, not passed. These checks and spot samples are limited detectors, not proof that meaning is preserved; escaped incidents are tracked in `00_Config/quality_incidents.json`.

## 6. Ownership

- The owner authorizes scope, provider changes and publication.
- The Worker profile runs through OpenCode Go under `HERDR_WORKER_PROTOCOL.md`. A Worker cannot change project policy, routing, quality thresholds or the guides without a separate order.
- A novel's configuration owns that novel's data and voice, not the engine.
- MoonRead consumes verified output and never changes source, glossary or work files.

### OpenCode Go transport

The novel's provider config passes the complete `provider/model#variant` reference through the provider runner's stdin contract. The shared helper runs the OpenCode command line with a private server and a text-only agent that has no tools, in a temporary location, so it cannot read or edit novel state. Only one completed `stop` step becomes the answer; malformed, empty, partial, tool and error results are rejected. Usage counters are kept as reported; a subscription cost of zero says nothing about remaining allowance.

### Replay

`python3 -m novel_engine.replay` re-runs recorded chapters with the recorded provider answers and compares the output with a reference set built by the previous engine. The reference set and the recordings are local data under a novel checkout's `04_Work/`; they are not in Git. A change to the engine is checked against it before merge.

## 7. Boundaries

- `03_Raw` is input; `05_Output` is product.
- Experiment files never overwrite production files.
- No provider key, and no transcript that contains one, is committed.
- No command falls back to another novel.
- A chapter is not complete without the output checks, Sentinel, and the spot check where the run calls for one.
- Tracked files contain no machine-specific paths; `scripts/verify.py` checks this.

## 8. Production constraints from earlier runs

- Before republication, adjudicate the open DSE ch140–160 glossary and HGD ch149/203/206 sample findings against source, output and glossary. These are not all confirmed defects. See [audit evidence](../07_Reports/governance_detection_fix_20261115.md). Never waive thresholds or rewrite output automatically.
- The Dec 4 Code extensions were source-backed through Investing ch095 (Thai title added) and Fusionpunk ch082. Fusionpunk ch083+ lacked a free English source, not a quality pass or failure. Require new source evidence to continue. Use frozen local English context per batch; keep private inputs under ignored `04_Work/code_orders/` out of Git.
- Investing's returns mean rewards, not time loops. Preserve its separate voice and setup evidence (bounded pilot, 10 in-sample and 10 fixed-seed out-of-sample chapters within the first sixty). Source-pending drafts such as Young God need source verification, glossary review and a bounded pilot; an English listing account is not proof of original authorship.
- Historical approvals included Ten Day Ultimatum ch011–020 after QA route correction and Infinite Regressor Stories ch021–030 replacing Pipe with Lean. Neither past approvals nor extra local files extend scope. Follow the registry for current ranges and translator labels.
- The November Go routes selected DeepSeek V4.1 Flash and Claude Haiku 5.5, not Gemini. Follow each current `.system/providers.yaml`; old benchmark traces do not establish quota or authorize paid comparisons, unattended continuation or alternate routes.
