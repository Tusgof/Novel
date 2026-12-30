# แม่แบบเรื่องใหม่ต่างจากแม่แบบของแต่ละเรื่องตรงไหน

ตั้งแต่แกนใหม่ `novel_engine` เป็นต้นไป คำสั่งตั้งเรื่องใหม่จะคัดลอก `prompts/` และ `00_Templates/` จากชุดเดียวใน `novel_engine/templates/` เสมอ จากเดิมที่คัดลอกจากเรื่องที่ `--config` ชี้ เรื่องที่มีอยู่แล้วไม่ถูกแก้ และเครื่องเดิมยังทำงานแบบเดิม

ชุดต้นแบบคัดลอกมาจาก `A Gacha Addicts Fusionpunk Life` ซึ่งเป็นเรื่องสุดท้ายในทะเบียนที่มีครบทั้งสองโฟลเดอร์ รวม 15 ไฟล์ (`prompts/` 9 ไฟล์ และ `00_Templates/` 6 ไฟล์) ไม่มีการแก้เนื้อหา

## ตารางเทียบ

- **เหมือน** คือเนื้อหาตรงกับต้นแบบทุกตัวอักษร
- **ต่าง N** คือต่างจากต้นแบบ N บรรทัด นับบรรทัดที่มีเฉพาะฝั่งใดฝั่งหนึ่งรวมกัน บรรทัดที่ถูกแก้จึงนับเป็น 2
- **ไม่มี** คือเรื่องนั้นไม่มีไฟล์นี้

| ไฟล์แม่แบบ | Deep Sea Embers | Horror Game Developers | Infinite Regressor Stories | Re Zero Watching Him Die Again and Again | One Hit Kill Swordmaster | Ten Day Ultimatum | Investing in My Crippled Wife | Im a Young God Wont You Raise Me | A Gacha Addicts Fusionpunk Life |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `prompts/formatting.md` | เหมือน | เหมือน | ต่าง 10 | ต่าง 54 | เหมือน | เหมือน | เหมือน | เหมือน | เหมือน |
| `prompts/literal_translation.md` | ต่าง 3 | ต่าง 10 | ต่าง 3 | ต่าง 18 | เหมือน | ต่าง 3 | เหมือน | เหมือน | เหมือน |
| `prompts/qa_judge.md` | ต่าง 3 | ต่าง 37 | ต่าง 5 | ต่าง 33 | เหมือน | ต่าง 3 | เหมือน | เหมือน | เหมือน |
| `prompts/refinement.md` | ต่าง 5 | ต่าง 11 | ต่าง 5 | ต่าง 26 | เหมือน | ต่าง 5 | เหมือน | เหมือน | เหมือน |
| `prompts/term_extraction.md` | ต่าง 12 | ต่าง 24 | ต่าง 12 | ต่าง 23 | ต่าง 12 | ต่าง 12 | ต่าง 10 | ต่าง 10 | เหมือน |
| `prompts/term_harvest.md` | เหมือน | ไม่มี | ไม่มี | ไม่มี | เหมือน | เหมือน | เหมือน | เหมือน | เหมือน |
| `prompts/term_suggestion.md` | ต่าง 17 | ต่าง 17 | ต่าง 17 | ต่าง 42 | ต่าง 17 | ต่าง 17 | ต่าง 10 | ต่าง 10 | เหมือน |
| `prompts/title_literal_translation.md` | ต่าง 7 | ต่าง 9 | ต่าง 7 | ต่าง 17 | ต่าง 7 | ต่าง 7 | ต่าง 7 | ต่าง 7 | เหมือน |
| `prompts/title_refinement.md` | ต่าง 6 | ต่าง 12 | ต่าง 6 | ต่าง 17 | ต่าง 6 | ต่าง 6 | ต่าง 4 | ต่าง 4 | เหมือน |
| `00_Templates/Chapter-Template.md` | เหมือน | เหมือน | เหมือน | เหมือน | เหมือน | เหมือน | เหมือน | เหมือน | เหมือน |
| `00_Templates/Novel-Profile.yaml` | เหมือน | เหมือน | เหมือน | เหมือน | เหมือน | เหมือน | เหมือน | เหมือน | เหมือน |
| `00_Templates/Research-Profile.yaml` | เหมือน | เหมือน | เหมือน | เหมือน | เหมือน | เหมือน | เหมือน | เหมือน | เหมือน |
| `00_Templates/Run-Template.md` | เหมือน | เหมือน | เหมือน | เหมือน | เหมือน | เหมือน | เหมือน | เหมือน | เหมือน |
| `00_Templates/Term-Manual.md` | เหมือน | เหมือน | เหมือน | เหมือน | เหมือน | เหมือน | เหมือน | เหมือน | เหมือน |
| `00_Templates/Term-Template.md` | ต่าง 16 | ต่าง 16 | ต่าง 16 | ต่าง 17 | ต่าง 16 | ต่าง 16 | ต่าง 6 | ต่าง 6 | เหมือน |

## ไฟล์ที่มีเฉพาะบางเรื่อง

ไฟล์เหล่านี้ไม่อยู่ในชุดต้นแบบ เรื่องใหม่จึงไม่ได้รับ แม้ `--config` จะชี้เรื่องที่มีไฟล์เหล่านี้

| ไฟล์ | เรื่องที่มี |
| --- | --- |
| `00_Templates/Batch-Rollout-Checklist.md` | Deep Sea Embers, Horror Game Developers, Infinite Regressor Stories, Re Zero Watching Him Die Again and Again, One Hit Kill Swordmaster, Ten Day Ultimatum |
| `00_Templates/Recovery-Drill-Checklist.md` | Deep Sea Embers, Horror Game Developers, Infinite Regressor Stories, Re Zero Watching Him Die Again and Again, One Hit Kill Swordmaster, Ten Day Ultimatum |
| `00_Templates/Worker-Bounded-Batch-Prompt.md` | Deep Sea Embers, Horror Game Developers, Infinite Regressor Stories, Re Zero Watching Him Die Again and Again, One Hit Kill Swordmaster, Ten Day Ultimatum |

## จุดที่ควรรู้ก่อนใช้ชุดนี้ตั้งเรื่องใหม่

ชุดต้นแบบยังมีข้อความเฉพาะเรื่องหรือเฉพาะภาษา เพราะคัดลอกมาโดยไม่แก้ เรื่องใหม่ทุกเรื่องจะได้ข้อความนี้ไปด้วย และควรปรับหลังตั้งเรื่อง

- `prompts/term_extraction.md` และ `prompts/term_suggestion.md` ระบุชื่อเรื่องต้นแบบและภาษาเดิมของเรื่องนั้น
- `prompts/literal_translation.md`, `prompts/term_extraction.md`, `prompts/title_literal_translation.md` และ `prompts/title_refinement.md` เขียนไว้สำหรับต้นฉบับภาษาอังกฤษ แต่ค่าตั้งต้นของการตั้งเรื่องใหม่คือต้นฉบับภาษาจีน
- `prompts/title_literal_translation.md` และ `prompts/title_refinement.md` กำหนดสรรพนามผู้เล่าตามเรื่องต้นแบบ
- `00_Templates/Term-Manual.md` ระบุรหัสของ Deep Sea Embers เหมือนกันทุกเรื่อง
