# Translate a batch

**What.** The Lean production pipeline for one novel: project approved glossary terms into a source copy → literal translation per block → whole-chapter refinement in the novel's voice → QA against the original → local formatting → guardrails and Sentinel on staging → promotion into `05_Output`. New terms are harvested as `proposed`, never auto-approved.

**How the owner asks.** "ช่วยแปล [เรื่อง] [ช่วงตอน] …" — see `docs/operator-guide.md`, section "แปลต่อ".

**Drive it.**
```bash
novel-pipeline --config "<Novel>/.system/config.yaml" preflight
novel-pipeline --config "<Novel>/.system/config.yaml" translate-titles --range ch211-ch215 --run-id <id>
novel-pipeline --config "<Novel>/.system/config.yaml" lean-run --chapters ch211-ch215 --run-id <id> --dry-run
novel-pipeline --config "<Novel>/.system/config.yaml" lean-run --chapters ch211-ch215 --run-id <id>
novel-pipeline --config "<Novel>/.system/config.yaml" status --run-id <id>
```
`translate-titles` calls a provider and writes each chapter's Thai title to `<Novel>/04_Work/<chapter>/title.json`. Add `--resume` to `lean-run` to reuse valid checkpoints after an interruption.

**Verify.** The chapter files exist under the novel's `05_Output/`, the run's Sentinel result for the batch scope has no blocker or major findings ([quality-gates.md](quality-gates.md)), and a spot-check reads the first, last, and one middle chapter against source. Then publish ([moonread-publish.md](moonread-publish.md)) if the batch is for readers.

**Gotchas.**
- Keep batches small (5 chapters): longer runs raise timeout, QA hard-fail, and glossary-drift risk.
- A missing Thai title file for a chapter whose source has a named title, or a title that contradicts an approved glossary term, stops the whole run (status `blocked`, exit code 2). Neither `--dry-run` nor `preflight` checks the title files, so run `translate-titles` first.
- A QA `FAIL`, an unusable QA answer or a failed QA provider goes to the configured fallback judge; a failed rule check quarantines the chapter at once. A chapter that still fails is quarantined and the run continues with the next chapter. A provider that cannot be run after its last route stops the whole run. None of these is a reason to force-accept.
- A run with quarantined chapters ends with status `partial` and exit code 0: read `<Novel>/04_Work/_lean_runs/<run-id>/lean_run_report.json`, not the exit code.
- Provider routing and fallbacks come from each novel's `<Novel>/.system/providers.yaml`; do not edit routing to get a run through.
- Current Go model/variant and Worker checks are in [provider-routing.md](provider-routing.md); historical checkpoints are invalidated by a route change, so inspect rerun scope before resume.
- `preflight` blocks when one of the novel's folders `.system`, `01_Glossary`, `03_Raw`, `04_Work`, `05_Output`, `06_Logs`, `07_Reports` is missing. `03_Raw`, `04_Work`, `05_Output` and `06_Logs` are local and not in Git.
