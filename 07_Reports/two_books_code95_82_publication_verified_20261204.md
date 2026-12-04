# MoonRead Code chapters 76–95 and 76–82: verified publication

**Measured:** the release added 27 `[Code]` chapters to
[MoonRead](https://novel-pink-nu.vercel.app): 20 for *Investing in My
Crippled Wife* (ch076–ch095) and 7 for *A Gacha Addict's Fusionpunk Life*
(ch076–ch082). The two tables of contents now report 95 and 82 entries.
Gacha ch083+ is not published because the free English source ends at ch082;
13 of the requested 20 Gacha chapters are source-blocked, not a quality
failure.

- Commit `45b9d54c8030fcadc4b9369ea09ae8ed309a5b65` passed the exact-main
  `tests` workflow ([run 47319013089](https://github.com/Tusgof/Novel/actions/runs/47319013089)),
  including scoped generation, reader build and persisted-state regressions.
- The Vercel Production deployment for that commit reported `success`
  (`https://vercel.com/tusgofs-projects/novel/HuHXL57PjGPZ1Q8xR9tDStcC9UF`).
- Scoped `publish:verify` ran twice (one book per run to keep the retained
  snapshot valid): 297 then 304 available chapters, 0 missing, 0 rejected;
  Sentinel 0 blocker / 0 major / 0 minor / 0 info; ESLint, Next build and the
  Playwright smoke test passed on the rebased reader code.
- Public checks at `2026-12-04T10:51:42Z` confirmed the Thai book title
  “ลงทุนกับภรรยาพิการของผม: ทุกผลตอบแทนทำให้ผมแข็งแกร่งขึ้น”, the 95/82 TOC
  counts, and readable live chapter pages for Investing ch095 and Gacha ch082.
- Spot checks against source covered Investing ch076/ch085/ch095 (no CJK,
  no truncation, tails match) and Gacha ch076/ch082 (no CJK; the ch076 and
  ch082 refinement repairs left preserved pre-repair evidence).
- Follow-up repair `5bbb323147cb27c5de818e625af968f7fbd1ad16` translated the
  English skill/status labels in Investing ch076–ch095 to Thai; the mapping is
  in `07_Reports/investing_english_skill_labels_thai_20261204.md`. The series'
  rank/level notation (`SSS`, `SUPREME`, `Unique`, `Lv.`, `x10`) is retained.
  A spacing-only follow-up `f45eef387978ddd6a4c9337709139e0a05c43e19` restored
  clause spaces around the Thai terms; it changed no words. A third pass
  `7b837cbfabd8852c88b5bf673a23161dce6a61ac` added 32 approved glossary terms
  and re-ran the affected chapters through Lean (Haiku literal + DeepSeek
  refinement); ch087 needed a one-word typo repair and three extra terms, and
  ch089 UI labels were normalized. This is the revision now deployed. The
  final pipeline-refined chapter 087 was rechecked live at
  `2026-12-04T13:51:09Z`. A green gate is not proof of full semantic fidelity.

Only these 27 first-publication IDs are recorded here. No new reader incident
is asserted. The ledger append does not change the reader.
