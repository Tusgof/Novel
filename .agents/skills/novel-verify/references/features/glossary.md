# Glossary

**What.** Each novel keeps its glossary in its local `01_Glossary/`. Terms are harvested from translated chapters, proposed with evidence, reviewed, and approved; only approved terms are projected into the literal pass.

**How the owner asks.** Usually as part of translation or repair; directly as "ตรวจ glossary …" or an audit request (`docs/operator-guide.md`, section "ตรวจคุณภาพ").

**Drive it.** Harvested terms are in the run's `<Novel>/04_Work/_lean_runs/<run-id>/<chapter>/glossary_proposed.json`; approving one means creating its note in the novel's `01_Glossary/` (or editing the note if one exists), a Markdown file whose frontmatter sets `original_term`, `thai_term`, `category` and `status: approved`. Copy `category` from the proposal: it decides how serious a missing term is at the Sentinel gate. `character`, `entity`, `title`, `system`, `skill` and `rank` are blockers; `organization`, `location`, `item`, `technique` and `event` are major; any other category is minor. A blocker or major finding quarantines the chapter.

**Verify.** Sentinel reports no rejected variant and no missing approved term for the affected chapters ([quality-gates.md](quality-gates.md)).

**Gotchas.**
- Agents propose; the owner approves. Never promote `proposed` terms to approved on your own.
- Novels never share glossaries: each `--config` selects its own novel's context, and the resolver refuses a sibling novel's files.
