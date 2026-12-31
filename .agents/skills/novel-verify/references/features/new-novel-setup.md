# Set up a new novel

**What.** Scaffold a new novel folder, fetch raw source, prepare glossary, title files, and the novel's voice, then run a small bounded Lean pilot before any production batch.

**How the owner asks.** "ช่วย setup นิยายใหม่ ชื่อ … ลิงก์ fetch …" — see `docs/operator-guide.md`, section "ตั้งเรื่องใหม่".

**Drive it.**
```bash
novel-pipeline --config "<Existing Novel>/.system/config.yaml" init-novel --project-root "<New Novel>" --title "<Title>" --source-url "<TOC URL>" --adapter <adapter>
novel-pipeline --config "<New Novel>/.system/config.yaml" fetch
novel-pipeline --config "<New Novel>/.system/config.yaml" fetch --chapter-id ch001
novel-pipeline --config "<New Novel>/.system/config.yaml" preflight
novel-pipeline --config "<New Novel>/.system/config.yaml" translate-titles --range ch001-ch003 --run-id <id>
novel-pipeline --config "<New Novel>/.system/config.yaml" lean-run --chapters ch001-ch003 --run-id <id> --dry-run
```
`init-novel` takes only provider settings, formatting and batch sizes from the existing novel. The new folder gets its own `.system/` files, `NOVEL_PROFILE.yaml`, `RESEARCH_PROFILE.yaml`, a voice file and the two title prompts. Without `--adapter` the new novel accepts source from local files only; it never inherits the existing novel's adapter.

**Verify.** The new folder has its own `<Novel>/.system/config.yaml`, `<Novel>/NOVEL_PROFILE.yaml`, and `<Novel>/.system/lean_voice.md`; raw chapters are present without sequence gaps; the pilot output passes the quality gates ([quality-gates.md](quality-gates.md)) and reads correctly against source.

## After scaffolding, before the first fetch

- The config loads: `preflight` runs and names the new novel, not the existing one.
- `NOVEL_PROFILE.yaml` has the right title, aliases, languages and genre.
- You can name one table-of-contents URL, one sample chapter URL, one sample title and one expected body paragraph. If you cannot, do not fetch yet.
- Fetching from a new site is new source access: it needs the owner's scope.

## After the first fetched chapter

- `fetch` with no chapter prints a manifest whose first entries are real chapter titles in order.
- `<Novel>/03_Raw/ch001/source.json` exists, the title and body are not swapped, the body is prose and not navigation, advertisements or page furniture.
- The text has no replacement characters and no mojibake. Check more than one chapter before a batch fetch.

## Research profile

`RESEARCH_PROFILE.yaml` is prompt context, not a wiki. Fill only verified, durable fields (synopsis, tags, style notes, reader expectations, review summary, terminology, reference links); leave an uncertain fact out or put it in `notes`.

| `status` | Meaning | `preflight` |
|:--|:--|:--|
| `pending` | only scaffolded | blocks |
| `drafted` | first research pass done, required fields filled | allows a bounded pilot, reported as degraded |
| `active` | reviewed by the owner | ready |

A profile with a required field empty blocks whatever its status.

## A new source adapter

Add one only when no existing adapter in `novel_engine/adapters/` handles the site, and never add a network dependency without approval.

- Subclass `FetchAdapter` (`novel_engine/adapters/base.py`) and implement `build_manifest()`, `extract_content(html, encoding=...)` and `fetch_chapter_text(meta)`.
- The manifest is ordered, has no duplicate or navigation links, and uses normalized URLs.
- Extraction names the exact content container first; a fallback starts only after the title/body boundary and stops at known footer or advertisement markers.
- Decoding tries a small ordered set of encodings and rejects output with replacement characters; validation fails on mojibake before any translation.
- Register it with `register_adapter` in `novel_engine/adapters/__init__.py`, set `source.adapter` in the novel's config, and add tests beside `tests/test_engine_adapters.py`.
- Stop and report when the site is rendered by script, the encoding cannot be made deterministic, or sample chapters disagree about the page structure.

**Gotchas.**
- A new novel does not inherit another novel's voice or glossary.
- Register the novel in `00_Config/novel_registry.json` with `reader.enabled: false` before the pilot: Sentinel does not know an unregistered novel, and the run then dies after its provider calls with no run report. Enable the reader only when the novel is ready to appear in MoonRead.
