# Preflight, status, and recovery

**What.** Read-only readiness checks, run status, and resuming interrupted runs.

**Drive it.**
```
novel-pipeline --config "<Novel>/.system/config.yaml" preflight
novel-pipeline --config "<Novel>/.system/config.yaml" status --run-id <id>
novel-pipeline --config "<Novel>/.system/config.yaml" resume --run-id <id> --manual-action-mode stop
```

**Verify.** `preflight` lists every provider as `ready` and shows no **Blocking** item.

**Gotchas.**
- Provider configs name commands, not machine paths. If a provider shows as missing, fix PATH rather than writing an absolute path into a config.
- Preserve unrelated edits. Isolate large changes; never reset, stash or hide someone else's work.
- Use the novel's `00_Templates/Recovery-Drill-Checklist.md` where present. Inspect Git history first; only restore with owner approval. Never restore runtime data from Git.
- Tests: `python -m unittest tests.test_engine_config tests.test_engine_setup tests.test_engine_run tests.test_engine_stages tests.test_engine_adapters` at the root.
