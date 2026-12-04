# Investing chapters 76–95: English skill/status labels translated to Thai

**Measured:** the 20 new chapters now render skill, status and system terms in
Thai instead of English. The repair changed only the listed terms; sentence
structure, names, ranks and the chapter titles were not rewritten. The
pre-repair copies are in the local ignored
`Investing in My Crippled Wife/04_Work/investing_english_repair_backup_20261204/`.

## Mapping applied

| English | Thai | Occurrences |
|:--|:--|--:|
| Ironclad Body | กายาเกราะเหล็ก | 2 (+2 longer forms) |
| Golden Body | กายาทองคำ | 1 (+1 longer form) |
| Diamond Body | กายาเพชร | 1 |
| Constitution Evolution | วิวัฒนาการกายา | 2 |
| Adrenaline Burst | ระเบิดอะดรีนาลีน | 4 |
| Adrenaline Rush | อะดรีนาลีนพลุ่งพล่าน | 3 |
| Amplification | การขยายพลัง | 9 |
| Glacial Edge Arts | วิชาคมน้ำแข็ง | 1 |
| Final Form | ร่างสุดท้าย | 1 |
| Glacial Descent | การดิ่งน้ำแข็ง | 1 |
| Dual Eclipse Arts | วิชาสุริยคราสคู่ | 2 |
| Pathfinder | ผู้ค้นหาเส้นทาง | 2 |
| Vitality Anchor | สมอพลังชีวิต | 1 |
| Indomitable Presence | สภาวะไม่ยอมจำนน | 1 |
| Iron Will | จิตใจเหล็กกล้า | 2 |
| Unyielding Spirit | จิตใจไม่ยอมจำนน | 2 |
| Pain Resistance | ความต้านทานความเจ็บปวด | 2 |
| Fire Resistance | ความต้านทานไฟ | 1 |
| Binding Threads | เส้นด้ายพันธนาการ | 1 |
| Intimidation | การข่มขู่ | 1 |
| Authority | อำนาจ | 7 |
| Peak Overload | โอเวอร์โหลดขั้นสูงสุด | 2 |
| Sunless Relinquary | แดนสละไร้ตะวัน | 1 |
| Ironclad Gorg | กอร์กเหล็กกล้า | 1 |
| Winter's Barrier | กำแพงเหมันต์ | 1 |
| Glacial Sweep | กวาดธารน้ำแข็ง | 1 |
| Ring Of Boundless Void | แหวนแห่งความว่างเปล่าไร้ขอบเขต | 1 |
| Foundation Stage | ขั้นรากฐาน | 1 |
| ICU | ไอซียู | 1 |
| Ryan | ไรอัน | 3 |

Established Thai from earlier chapters was reused: `กายาเกราะเหล็ก`,
`วิวัฒนาการกายา`, `ระเบิดอะดรีนาลีน`, `จิตใจเหล็กกล้า`,
`ความต้านทานความเจ็บปวด`, `การขยายพลัง`.

## Retained conventions

`SSS`, `SUPREME`, `Unique`, `Lv.` and `x10` remain as the series' existing
rank/level/quantity notation. Chapters 1–75 already use the same convention
(`SSS`, `SUPREME`, `Lv.`, `x2`, `PA`, `DCE`). No rank or count was changed.

## Final pipeline pass

The first pass was a deterministic term replacement. At the owner's request,
32 approved glossary entries were then added and the affected chapters were
re-run through Lean (`literal_translation` Haiku + `refinement` DeepSeek):

- ch076–ch078 and ch088–ch090 were re-translated and passed QA and Sentinel.
- ch087 was initially quarantined on a typo (`หมดติ` for `หมดสติ`). A
  source-backed one-word fix was applied to the refined checkpoint, three
  remaining skill/rank names were added to the glossary, and ch087 passed on
  the following pipeline runs.
- ch089's remaining UI labels (`Moderate High`, `[YES / NO]`) were normalized
  to Thai after its run.

Pre-pipeline copies: `04_Work/investing_reterm_pre_pipeline_20261204/`.

## Checks

- All 20 files: no CJK; only the retained rank/level tokens remain in Latin.
- Maximum paragraph length 693 characters (limit 700); chapter H1 titles
  unchanged and equal to their approved title sidecars.
- Sentinel and the scoped MoonRead publish gate are rerun after the final
  pipeline pass.
- Prevention: the 32 terms are now approved glossary entries, so ch096+ will
  apply them in the literal pass before refinement.
