# Architecture: Novel Translation Workspace

Current ownership only; historical migrations are in Git/evidence, not this file.

For observed state use `python scripts/workspace_health.py status` and the selected run's status, not historical totals.

## 1. Product Boundary

The workspace translates source web novels into Thai and publishes only verified Markdown to MoonRead. It supports multiple novels, languages, source adapters, novel-specific voice profiles, auditable bounded runs, recovery, and quality gates.

The selected novel is always explicit. The runtime must never infer DSE from the current directory, a missing config argument, or a provider helper path.

## 2. Two-Level Architecture

### Project layer: `Novel/` (Layer 0)

This is the multi-novel system and owns behavior that must be safe for every novel:

| Area | Canonical location | Responsibility |
| --- | --- | --- |
| Shared runtime | `novel_pipeline/` | CLI, Lean stages, config loading, ledger/artifact helpers, provider execution |
| Shared helpers | `scripts/` | OpenRouter shim, deterministic guardrails, Sentinel, source/reader checks |
| OpenCode execution | `scripts/opencode_provider_shim.py`, `.opencode/agents/novel-worker.md` | Go text-stage transport and the bounded Worker profile; credentials remain outside the repository |
| Registry and shared policy | `00_Config/` | novel registry, cross-novel quality thresholds, reader policy |
| Reader | `MoonRead/` | generated reader content, UI, publish verification, lint/build/smoke |
| Operation | `AGENTS.md`, `NOVEL_OPERATOR_GUIDE.md`, `HERDR_WORKER_PROTOCOL.md` | safety, operator commands and bounded handoffs |
| Evidence | root `01_Research_Log/`, `07_Reports/` | curated conclusions; generated Sentinel runs live under ignored `07_Reports/generated/`; read-only scope index in `scripts/workspace_health.py` |
| Quality measurement | `00_Config/quality_incidents.json` | evidenced publication/reader-incident cohorts; no duplicate current chapter tally |

Project-layer code may read a selected novel context, but it must not contain default paths to a specific novel. Shared code must use `AppConfig.workspace` and the selected config's registry identity.

### Runtime boundary

- The root `novel_pipeline/` package is the only canonical runtime package.
- Runtime selection belongs to each registered novel config, not a count in this document.
- `Deep Sea Embers/novel_pipeline/__init__.py` is only a compatibility shim; it redirects submodule resolution to the root package. It is not a second engine.
- The 36 old DSE-local runtime modules were removed; their migrated root counterparts retain historical recovery support. Git preserves the old source history.
- `novel_pipeline/pipeline.py` remains as a compatibility/recovery module for historical tests and artifacts. Lean production dispatch does not call its legacy end-to-end runner, and the CLI rejects legacy stage commands for Lean configs.
- Provider-free runtime verification does not authorize a provider-backed batch.

### Novel layer: `<Novel>/` (Layer 1 and Layer 2)

Each novel is an isolated Obsidian vault and runtime context:

| Area | Canonical location | Responsibility |
| --- | --- | --- |
| Runtime selection | `<Novel>/.system/config.yaml` | novel ID, source language, source adapter, `pipeline_engine`, batch/chunk policy |
| Provider policy | `<Novel>/.system/providers.yaml` | stage routes and fallbacks; helper paths must resolve to this novel or root shared scripts |
| Novel voice | `<Novel>/.system/lean_voice.md`, `style_profiles.yaml`, `RESEARCH_PROFILE.yaml` | compact refine guidance, genre, tone, source-specific context |
| Terms and policy | `<Novel>/01_Glossary/`, `02_Database_Views/` | approved terms, aliases, rejected variants, Obsidian notes and novel-specific policies |
| Source | `<Novel>/03_Raw/` | fetched source and manifest; source of truth for translation input |
| Run state | `<Novel>/04_Work/`, `<Novel>/06_Logs/` | bounded checkpoints, artifacts, append-only ledger, recovery state |
| Product | `<Novel>/05_Output/` | final Thai Markdown only; never used as source input |
| Evidence | `<Novel>/07_Reports/` | novel-specific reports and checkpoints |

Novel-layer rules may tune voice, terminology, source parsing, and known false positives. They may not silently change shared quality gates, provider safety, or reader publication policy.

## 3. Context Contract

Every command that can read or write novel data must receive an explicit `--config <Novel>/.system/config.yaml`. The loader derives the novel root from that config path and constructs every runtime path from it.

Provider helper resolution follows this order only:

1. `<Novel>/scripts/<helper>` if the novel owns a helper;
2. `<Workspace>/scripts/<helper>` for shared helpers;
3. fail closed if the helper does not exist.

Sibling novel paths are rejected. Provider `--cd` must equal the selected novel root. The root CLI has no DSE default config.

Production checkpoint and trace paths stay under the selected novel's
`04_Work/_lean_runs/`; experiment paths stay under its `04_Work/`. Run IDs are
single safe directory names, and resume cannot change the original chapter scope.
New-novel scaffolding selects Lean and creates its own voice profile, not a copy
of the template novel's character policy.

The old copies under novel folders are compatibility files only; they are not canonical entrypoints. New work uses the root package and root shared scripts. Provider helper resolution rejects absolute or relative paths that escape the selected novel or root `scripts/` boundary.

## 4. Production Lean Pipeline

All registered novel configs currently declare `pipeline_engine: lean`. `novel-pipeline run` dispatches to the chapter-aware Lean engine for those configs; the explicit `lean-run` command is available for diagnostics.

```text
explicit novel config
  -> verify raw source and novel context
  -> project approved, chapter-relevant glossary terms into a source copy
  -> literal translation in transport-safe blocks
  -> assemble the chapter
  -> refine once with the novel's compact style profile
  -> chapter-level QA against original source + refined text (literal retained for rule checks)
  -> local Markdown spacing normalization (no AI content rewrite)
  -> deterministic output validation
  -> stage candidate Markdown under 04_Work/_lean_runs/<run-id>/_staged_output
  -> blocking Sentinel on the staged candidate only
  -> atomically promote verified Markdown into 05_Output
```

The original source remains the semantic source of truth. Harvested terms are proposals until reviewed; they are never silently promoted to the production glossary. Checkpoints and provider traces live under `<Novel>/04_Work/_lean_runs/<run-id>/`, not in product output.

Production runs remain bounded by explicit chapter range and run ID, but they are recover-and-continue by default. A chapter-local provider failure, validation failure, QA hard-fail, or Sentinel blocker/major finding quarantines only that chapter, preserves its checkpoints for recovery, and lets later chapters continue. The worker stops only for a global blocker such as exhausted provider routes/credit, a required manual decision, missing source scope, unexpected scope expansion, or a workspace/security violation.

Shared Lean prompts live in root `prompts/lean/`; only the refinement voice is
novel-specific. Production Sentinel always includes deterministic guardrails,
regardless of an inherited experiment skip flag.

No product file is written before that chapter passes its production gate. A failed chapter gate leaves that chapter's existing `05_Output` unchanged while other passing chapters may be promoted independently. The run report records staged paths, promotion results, Sentinel results, and quarantined chapters.

Promotion is atomic per file, not a multi-file transaction. If a disk error occurs
after some files are promoted, the run stops as a global runtime failure and
reports those exact paths; already-promoted chapters remain valid.
Literal, refinement, QA and harvest honor their configured provider routes and
fallbacks; routing changes require separate authorization.

## 5. Guardrail Ownership

1. provider response validation: shared runtime
2. chapter QA: shared runtime plus novel style profile
3. deterministic output checks: root `scripts/check_output_quality_guardrails.py`
4. glossary coverage and conflict checks: shared runtime plus novel glossary
5. Sentinel: root `scripts/sentinel_quality_report.py`
6. MoonRead generation and reader checks: `MoonRead/`
7. human/Inspector spot-check: project acceptance gate

Fix recurring defects at the lowest layer that safely catches them. Promote a novel rule to project layer only after evidence shows it is cross-novel and has low false-positive risk.

Source-backed glossary coverage includes Chinese as well as Latin source terms
and explicit rejected variants. Missing source makes that check unverified, not
semantically green. These checks and Inspector samples are limited detectors,
not a proof of meaning preservation; track escaped incidents separately.

## 6. Ownership

- The owner authorizes scope, provider changes and publication. The Inspector checks architecture, layer promotion, acceptance evidence and integration within that authority.
- The current Worker profile uses OpenCode Go through the HERDR sequence. Historical Luna handoffs are compatibility evidence. A Worker cannot change project policy, routing, quality thresholds, or canonical docs without a separate authorized order.
- Novel configuration owns data and voice for that novel, not the shared runtime.
- MoonRead consumes verified generated content and never mutates translation source, glossary, ledger, or work artifacts.

### OpenCode Go transport

The selected novel's provider config passes the complete `provider/model#variant`
reference through the existing ProviderRunner stdin contract. The shared shim runs
native OpenCode CLI with a private server and a text-only, tool-denied agent in a
temporary location, so it cannot read or edit novel state. Only one completed
`stop` step becomes assistant output; malformed, empty, partial, tool, and error
results are rejected. Native usage counters are retained without inferring Go
allowance or dollar spend from a subscription cost of zero. The execution Worker
is a separate child session with an explicit work order, not this text agent.

## 7. Non-Negotiable Boundaries

- `03_Raw` is source input; `05_Output` is product output.
- `06_Logs/run_ledger.jsonl` is append-only.
- Experiment artifacts never overwrite production artifacts.
- No provider key or transcript containing credentials is committed.
- No command may silently fall back to DSE or another sibling novel.
- A command must not mutate novel identity with `--novel`; the selected `.system/config.yaml` is authoritative.
- No experiment or production run is complete without deterministic checks, blocking Sentinel, and the major-run spot-check policy where applicable.

## 8. Production constraints from earlier runs

- Before republication, adjudicate the open DSE ch140–160 glossary and HGD ch149/203/206 sample findings against source, output and glossary. These are not all confirmed defects. See [audit evidence](07_Reports/governance_detection_fix_20261115.md). Never waive thresholds or rewrite output automatically.
- The Dec 4 Code extensions were source-backed through Investing ch095 (Thai title added) and Fusionpunk ch082. Fusionpunk ch083+ lacked a free English source, not a quality pass or failure. Require new source evidence to continue. Use frozen local English context per batch; keep private inputs under ignored `04_Work/code_orders/` out of Git.
- Investing's returns mean rewards, not time loops. Preserve its separate voice and setup evidence (bounded pilot, 10 in-sample and 10 fixed-seed out-of-sample chapters within the first sixty). Source-pending drafts such as Young God need source verification, glossary review and a bounded pilot; an English listing account is not proof of original authorship.
- Historical approvals included Ten Day Ultimatum ch011–020 after QA route correction and Infinite Regressor Stories ch021–030 replacing Pipe with Lean. Neither past approvals nor extra local files extend scope. Follow the registry for current ranges and translator labels.
- The November Go routes selected DeepSeek V4.1 Flash and Claude Haiku 5.5, not Gemini. Follow each current `.system/providers.yaml`; old benchmark traces do not establish quota or authorize paid comparisons, unattended continuation or alternate routes.
