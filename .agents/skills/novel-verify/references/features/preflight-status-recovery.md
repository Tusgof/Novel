# Preflight, status, and recovery

**What.** Read-only readiness checks, run status, and resuming interrupted runs.

**Drive it.**
```bash
novel-pipeline --config "<Novel>/.system/config.yaml" preflight
novel-pipeline --config "<Novel>/.system/config.yaml" status --run-id <id>
novel-pipeline --config "<Novel>/.system/config.yaml" resume --run-id <id>
```

**Verify.** `preflight` lists every provider as `ready` and shows no **Blocking** item.

**Gotchas.**
- Provider configs name commands, not machine paths. If a provider shows as missing, fix PATH rather than writing an absolute path into a config.
- Preserve unrelated edits. Isolate large changes; never reset, stash or hide someone else's work.
- Inspect Git history first; only restore with owner approval. Never restore runtime data from Git.
- `resume` continues the chapter scope the run started with and reuses checkpoints whose inputs are unchanged; `--force`, `--until-chapter` and `--until-block` are refused.
- Tests: `python3 -m unittest tests.test_engine_config tests.test_engine_setup tests.test_engine_run tests.test_engine_stages tests.test_engine_adapters` at the root.
