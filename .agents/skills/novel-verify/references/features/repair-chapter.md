# Repair a chapter

**What.** Diagnose a reported defect in one chapter (a wrong term, a pronoun, leaked English or Chinese, truncation), fix its cause, redo only the affected chapter, and add a guardrail or test when the defect can recur.

**How the owner asks.** "ช่วยตรวจและซ่อม [เรื่อง] ตอน [เลข] ปัญหาคือ …" — see `docs/operator-guide.md`, section "ซ่อมตอน".

**Drive it.** Fix the cause first: the glossary note in `<Novel>/01_Glossary/`, the voice notes in `<Novel>/.system/lean_voice.md`, or the raw source in `<Novel>/03_Raw/`. A rerun with `lean-run --resume` or `resume` reuses every checkpoint whose inputs did not change and judges only a failed QA again, so without a fix it produces the same text; a changed term note, voice file or config file redoes every chapter in that run's scope, and every chapter that passes is written to `05_Output/` again, replacing any hand edit there. To redo one chapter, run `lean-run --chapters <chapter> --run-id <new id>`: every stage runs again, and if the chapter passes its gates the result replaces its file in `05_Output/`, including any hand edit there.

**Verify.** Classify the cause first: one chapter only, a wrong glossary entry, prompt or routing, a guardrail gap, or stale MoonRead content. After the fix, rerun the quality gates on that chapter ([quality-gates.md](quality-gates.md)), search the same batch for the same pattern, and regenerate MoonRead if the chapter is published.

**Gotchas.**
- Fixing the output text alone leaves the cause in place when it was a glossary or prompt problem; fix the source of the defect.
- A recurring defect class deserves a guardrail in `scripts/check_output_quality_guardrails.py` or a test, not only a manual edit.
