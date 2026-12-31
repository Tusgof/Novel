# Evidence, not current state

Find the newest JSON/Markdown pair for a scope (older evidence is retained):

```bash
python3 scripts/workspace_health.py reports --query dse-ch140-ch160
python3 scripts/workspace_health.py reports --query governance
```

The index is derived on demand from the files on disk, so there is no second
inventory to maintain.

Where raw Sentinel reports live (the `.md` and `.json` files whose names start with `sentinel_quality_` and end with a date and time):

- A raw report that a tracked file cites as evidence stays in Git at its original
  path in this folder, with its `.md` and `.json` together.
- The raw reports that nothing cited were removed from Git after
  `9ea2a76`. The owner's machine keeps a copy under `archive/sentinel-raw/`,
  which Git ignores and the `reports` command still searches. Any of them can be
  read from history: `git show 9ea2a76:07_Reports/<file name>`.
- New Sentinel machine runs go into ignored `generated/<UTC month>/` with unique
  names; attach only an inspected closure summary or selected regression evidence
  to a change.

Local raw texts, provider transcripts, browser data and credentials do not belong
in public reports.

Use `status` for current state and `quality` for escaped defects. Checkpoint counts
and cost records in old reports are dated evidence, never current publication
intent, remaining quota, or proof of semantic fidelity.

Start here for this repair: `governance_detection_fix_20261115.md`.
