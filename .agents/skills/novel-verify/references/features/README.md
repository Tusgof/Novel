# Novel Feature Map

One line per feature: what it is and where its details live. Commands assume the repository root as the working directory; the pipeline entry point is `novel-pipeline` (defined in `novel_engine/cli.py`). Without installing the package, `python3 -m novel_engine` run from the repository root takes the same arguments. Registered novels are listed in `00_Config/novel_registry.json`.

| Feature | What it does | Details |
|:--|:--|:--|
| Translate a batch | Lean production run for a bounded chapter range (5 chapters by default) | [translate-batch.md](translate-batch.md) |
| Repair a chapter | Find the cause of a defect in one chapter, fix only what is needed, prevent recurrence | [repair-chapter.md](repair-chapter.md) |
| Glossary | Review harvested term proposals; a term is approved by creating its glossary note, and approved terms feed the literal pass | [glossary.md](glossary.md) |
| Quality gates | Output guardrails and Sentinel on the touched scope | [quality-gates.md](quality-gates.md) |
| Publish to MoonRead | Regenerate reader content from verified output and verify the reader build | [moonread-publish.md](moonread-publish.md) |
| Set up a new novel | Scaffold, fetch raw source, pilot the voice | [new-novel-setup.md](new-novel-setup.md) |
| Preflight, status, recovery | Readiness checks, run status, resuming interrupted runs | [preflight-status-recovery.md](preflight-status-recovery.md) |
| Provider and Worker routing | Verify OpenCode Go model/variant assignments and transport without changing output | [provider-routing.md](provider-routing.md) |
| Reader snapshot and escaped defects | Derived state, evidence search, incident measurement and reproducibility limits | [workspace-health.md](workspace-health.md) |

Owner-facing phrasing for each request (Thai) is in `docs/operator-guide.md`; system structure is in `docs/architecture.md`.
