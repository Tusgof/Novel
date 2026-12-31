# ลบของตกค้าง ถอดรายงานดิบ และเขียนคู่มือใหม่ (PR ที่ 2 ส่วนหลัง) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** ลบไฟล์ที่ไม่มีอะไรอ่านแล้วออกจากโฟลเดอร์นิยายและ `scripts/` ถอดรายงาน Sentinel ดิบที่ไม่ถูกอ้างถึงออกจาก Git และเขียนคู่มือให้ตรงกับ `novel_engine` โดยผลแปลไม่เปลี่ยน

**Architecture:** ลบก่อน แล้วจึงเขียนคู่มือ ทุกการลบมีเทสต์โครงสร้างหนึ่งข้อที่จับได้ถ้าไฟล์กลับมาหรือถ้ามีอะไรยังอ่านไฟล์ที่ลบ คู่มือเขียนจากตารางข้อเท็จจริงชุดเดียวในแผนนี้ ซึ่งผู้ลงมือต้องยืนยันกับโค้ดก่อนเขียน และมีเทสต์จับลิงก์เสียกับคำสั่งที่ไม่มีแล้ว

**Tech Stack:** Python 3.11 ขึ้นไป (CI ใช้ 3.14), PyYAML, `unittest` จากไลบรารีมาตรฐาน, Markdown

**Spec:** `docs/superpowers/specs/2026-12-30-engine-rebuild-and-folder-cleanup-design.md` ข้อ 2, 3 และ 6 แผนนี้ครอบคลุมทุกรายการของข้อ 6 ที่แผน `2026-12-31-engine-switch-and-old-engine-removal.md` ยังไม่ได้ทำ

**ผลสำรวจที่แผนนี้อ้าง** (ไฟล์ในเครื่อง ไม่อยู่ใน Git): `.superpowers/sdd/pr2-prep/leftovers-and-reports.md`, `docs-and-skills.md`, `engine-switch-ledger.md` สองไฟล์แรกสำรวจที่ commit `1d6f96b` ตัวเลขในแผนนี้ตรวจซ้ำที่ `9ea2a76` (`main` หลัง merge PR #39) แล้ว

## Global Constraints

- ระบบปฏิบัติการ: macOS บนเครื่องเจ้าของ และ Linux บน CI เท่านั้น ห้ามเพิ่มโค้ดหรือคำสั่งตัวอย่างเฉพาะ Windows
- Dependency: `PyYAML>=6.0` เท่านั้น ห้ามเพิ่ม
- ห้ามเรียก provider และห้ามดึงต้นฉบับจากเว็บ
- ห้ามเปลี่ยนโมเดล เส้นทาง provider ข้อความ prompt จำนวนขั้นตอนแปล และพฤติกรรมตัวตรวจ พฤติกรรมของ `novel_engine/` เปลี่ยนได้เฉพาะสี่จุดที่ Task 2 และ Task 4 ระบุ
- ห้ามแก้ไฟล์ใน `<เรื่อง>/.system/` อ่านได้อย่างเดียว
- ห้ามแตะ: `prompts/lean/`, `MoonRead/` (ยกเว้น `MoonRead/README.md` ใน Task 6), `00_Config/` (ยกเว้น `00_Config/language_playbooks/chinese_to_thai.md` ใน Task 6), `01_Research_Log/`, ไฟล์ใต้ `07_Reports/` ของทุกเรื่อง และไฟล์ใต้ `07_Reports/` ระดับบนสุด (ยกเว้นการถอดไฟล์และ `README.md` ใน Task 3)
- ห้ามแก้ `.opencode/agents/novel-worker.md` เทสต์ผูกค่าแฮชของไฟล์นี้ไว้
- ห้ามแก้หรือลบ `scripts/openrouter_provider_shim.py` และ `scripts/opencode_provider_shim.py`
- ไฟล์ที่คงไว้ในโฟลเดอร์นิยาย: `.system/`, `.obsidian/`, `01_Glossary/`, `02_Database_Views/`, `07_Reports/`, `NOVEL_PROFILE.yaml`, `RESEARCH_PROFILE.yaml`, `README.md`, `LANGUAGE_PLAYBOOK.md`, `Deep Sea Embers/.gitignore` และ prompt ชื่อตอนสองไฟล์ต่อเรื่อง
- ไฟล์ที่ Git ติดตามห้ามมีเส้นทางเฉพาะเครื่อง (`/Users/…`, `/home/…`, ชื่อไดรฟ์)
- ชื่อที่ห้ามเปลี่ยน: ชื่อคำสั่ง `novel-pipeline`, โฟลเดอร์ `scripts/`, ชื่อโฟลเดอร์นิยาย และชื่อโฟลเดอร์ระดับบนสุดที่ขึ้นต้นด้วยตัวเลข (ย้ายใน PR ที่ 3)
- เทสต์เลิกได้เฉพาะเทสต์ของโค้ดที่ถูกลบใน PR นี้ ทุกข้อที่เลิกต้องมีชื่อและเหตุผลในรายงานของ Task
- ทำงานใน worktree ของ branch `refactor/engine-leftovers` ห้าม push ห้ามเปิด PR ผู้ลงมือ commit ได้ และทุก commit ลงท้ายด้วยบรรทัด `Co-Authored-By` ของโมเดลที่เขียน
- คำสั่งตรวจของทุก Task (รันที่ระดับบนสุดของ worktree ทั้งสามคำสั่งต้องผ่าน):
  - `python3 -m unittest discover -b`
  - `python3 -m unittest discover -s scripts`
  - `python3 scripts/workspace_health.py check`

## Review Focus

1. เรื่องที่ `providers.yaml` อ้าง `scripts\openrouter_provider_shim.py` และเคยมีสำเนาในโฟลเดอร์ของตัวเอง (Deep Sea Embers, Horror Game Developers, Infinite Regressor Stories, Re Zero) ต้องโหลดการตั้งค่าได้หลังลบสำเนา และตัวช่วยทุกตัวต้องชี้ที่ `scripts/` ระดับบนสุด (เทสต์ใน Task 1)
2. CI ไม่มีสำเนารายงานดิบในเครื่อง หลักฐานที่ `00_Config/quality_incidents.json` และรายงานสรุปอ้างถึงต้องยังอยู่ใน Git ทุกไฟล์ (เทสต์ใน Task 3)
3. หลังเจ้าของดึง `main` รายงานดิบจะอยู่ใต้ `07_Reports/archive/` เท่านั้น คำสั่ง `workspace_health.py reports --query` ต้องยังหาเจอ (เทสต์ใน Task 3)
4. ผู้ใช้พิมพ์ช่วงตอนผิดใน `translate-titles` ต้องเห็นข้อความหนึ่งบรรทัดและรหัสออก 1 ไม่ใช่ traceback (เทสต์ใน Task 4)
5. คู่มือมีลิงก์ไปไฟล์ที่ย้ายหรือถูกลบ หรือบอกให้รันคำสั่งที่ไม่มีแล้ว ต้องถูกจับด้วยเทสต์ ไม่ใช่พบตอนทำตามคู่มือ (เทสต์ใน Task 5)

---

## ข้อตัดสินที่แผนนี้ทำไว้

เจ้าของตรวจตารางนี้ก่อนอนุมัติแผน ข้อใดไม่ตรงใจ แก้ที่นี่ได้ก่อนลงมือ

| เรื่อง | ข้อตัดสิน | เหตุผล | ถ้าผิดจะเสียอะไร |
| --- | --- | --- | --- |
| สำเนา `openrouter_provider_shim.py` ในโฟลเดอร์นิยาย (4 ไฟล์) | ลบ ไฟล์ที่ `scripts/` ระดับบนสุดคงไว้ | ตัวโหลดหาในโฟลเดอร์ของเรื่องก่อนแล้วจึงหาที่ระดับบนสุด ตัวเล่นซ้ำคัดลอกเฉพาะ `scripts/` ระดับบนสุดอยู่แล้วและผ่าน 56 ตอน ไม่มีขั้นตอนใดใช้ provider นี้ | เรื่องที่กลับไปใช้ OpenRouter จะได้ตัวช่วยฉบับระดับบนสุด ซึ่งต่างจากสำเนาของ 3 เรื่อง |
| รายงาน Sentinel ดิบ | ถอดเฉพาะที่ `07_Reports/` ระดับบนสุด คงคู่ `.md`/`.json` ไว้ทั้งคู่เมื่อไฟล์ใดไฟล์หนึ่งถูกอ้างจากไฟล์ที่ Git ติดตาม รวมรายงานสรุป | เอกสารออกแบบยกเว้น "ไฟล์ที่ถูกอ้างเป็นหลักฐานจากไฟล์ที่ Git ติดตาม" รายงานสรุปก็เป็นไฟล์ที่ Git ติดตาม คงทั้งคู่เพราะ `.json` คือข้อมูลของ `.md` ที่ถูกอ้าง | คงไว้ 158 ไฟล์ แทน 29 ไฟล์ถ้าตีความแคบที่สุด |
| รายงานดิบ 14 ไฟล์ในโฟลเดอร์นิยาย | ไม่แตะ | เอกสารออกแบบระบุ `07_Reports/` ระดับบนสุด | เหลือรายงานดิบ 14 ไฟล์ใน Git |
| สำเนารายงานดิบในเครื่อง | ผู้คุมคัดลอกจาก Git ลง `07_Reports/archive/sentinel-raw/` ใน checkout หลักก่อน merge | เจ้าของยืนยันให้เก็บไฟล์ไว้ในเครื่อง การดึง `main` จะลบไฟล์ที่ตำแหน่งเดิม | ไม่มี ไฟล์อยู่ในประวัติ Git ที่ `9ea2a76` ด้วย |
| ตำแหน่งคู่มือ | `docs/operator-guide.md` (ไทย) และ `docs/architecture.md` (อังกฤษตามเดิม) แทน `NOVEL_OPERATOR_GUIDE.md` และ `ARCHITECTURE.md` | เอกสารออกแบบข้อ 6 | ลิงก์ภายนอก repo ที่ชี้ชื่อเดิมจะเสีย |
| `HERDR_WORKER_PROTOCOL.md`, `RESEARCH_LOG_FORMAT.md` | อยู่ที่เดิมจนถึง PR ที่ 3 แก้เฉพาะคำสั่งแบบ Windows และข้อความที่ขัดกับโค้ด | `.opencode/agents/novel-worker.md` อ้างชื่อไฟล์แรกและถูกผูกค่าแฮช PR ที่ 3 ต้องแก้เส้นทางอยู่แล้ว | ระดับบนสุดยังมีคู่มือสองไฟล์อีกหนึ่ง PR |
| ภาพแมว 4 ไฟล์ใน `Deep Sea Embers/reader-web/` | ย้ายไป `00_Assets/moonread_art/` ไม่ลบ | เป็นสำเนาเดียวที่ Git ติดตาม และอาจเป็นภาพต้นฉบับ | เก็บไฟล์ 2.5 MB ที่อาจไม่มีใครใช้ |
| playbook และ skill ใน Deep Sea Embers | ยกเนื้อหาที่ยังจริงเข้าคู่มือย่อย แล้วลบ | เอกสารออกแบบให้ลบ แต่วิธีเขียนตัวเชื่อมเว็บและวิธีกรอก `RESEARCH_PROFILE.yaml` ไม่มีที่อื่น | ถ้ายกมาไม่ครบ ต้องเปิดประวัติ Git |
| เรื่องใหม่จาก `init-novel` | ได้ prompt ชื่อตอนสองไฟล์เท่านั้น ไม่มี `00_Templates/` และไม่มี prompt อีกเจ็ดไฟล์ แม่แบบใน `novel_engine/templates/` ลดจาก 15 ไฟล์เหลือ 2 | ถ้าไม่แก้ เรื่องใหม่ทุกเรื่องจะได้ไฟล์ชุดเดียวกับที่แผนนี้ลบจากเก้าเรื่อง เอกสารออกแบบไม่ได้พูดถึงข้อนี้ | เรื่องใหม่ไม่มีแม่แบบโน้ตของ Obsidian ต้องดึงจากประวัติ Git |
| เก็บกวาดโค้ดใน `novel_engine/` | ทำสามจุด: `translate-titles` ไม่จบด้วย traceback, ลบสามเมทอดที่ไม่มีผู้เรียก, ขั้นแปลต้องรับที่เก็บ prompt เสมอ ตัวเลือกใน `--help` ไม่ถูกถอด | สามจุดนี้ถูกเลื่อนมาจาก PR #39 การถอดตัวเลือกเปลี่ยนรหัสออกจาก 1 เป็น 2 | ตัวเลือกที่ถูกปฏิเสธยังแสดงใน `--help` คู่มือจะบอกไว้ |
| `ensure_translation_ready` | ลบ ไม่ต่อเข้า `lean-run` | เครื่องเดิมไม่เคยเรียกสำหรับ Lean การต่อเข้าเปลี่ยนพฤติกรรม | ถ้าเจ้าของต้องการด่านนี้ ต้องเขียนใหม่ในงานถัดไป |
| ข้อค้นพบของ PR #39 ข้อ 1, 4, 5, 7 | ไม่เปลี่ยนโค้ด บันทึกในคู่มือ | เป็นพฤติกรรมตัวตรวจหรือพฤติกรรมการรัน ซึ่งงานนี้ห้ามเปลี่ยน | คงเดิม |
| คำที่ตรวจเฉพาะในสำเนาตัวตรวจของ Deep Sea Embers | รายงานรายการคำก่อนลบไฟล์ ไม่ย้ายเข้าคลังศัพท์ | การเพิ่ม `rejected_variants` เปลี่ยนผลตัวตรวจ | เจ้าของตัดสินจากรายการใน PR |
| การแปลจริงก่อน merge | ไม่ทำ | พฤติกรรมการแปลไม่เปลี่ยน การเทียบ 56 ตอนเป็นหลักฐาน | - |

## สิ่งที่แผนนี้ไม่ทำ

- ย้ายหรือเปลี่ยนชื่อโฟลเดอร์ (PR ที่ 3) รวม `HERDR_WORKER_PROTOCOL.md`, `RESEARCH_LOG_FORMAT.md` และช่อง `templates_dir` กับเส้นทาง ledger ใน `novel_engine/types.py`
- แก้พฤติกรรมที่สกิลนอก repo บรรยายผิด (ขั้น scan-only, force-accept, การทดลอง 20 ตอน) เอกสารออกแบบจำกัดไว้ที่ชื่อคำสั่งและเส้นทาง รายการอยู่ในข้อความ PR ให้เจ้าของตัดสิน
- แก้ `README.md` และ `LANGUAGE_PLAYBOOK.md` ในโฟลเดอร์นิยายสามเรื่อง
- กรณีชุดอ้างอิงที่อ่านไม่ได้ทั้งชุด (ข้อตัดสิน T3-A ของ PR #39)

## โครงไฟล์

| ไฟล์ | หน้าที่หลังแผนนี้ |
| --- | --- |
| `docs/operator-guide.md` | คู่มือสั่งงานฉบับเดียว ภาษาไทย |
| `docs/architecture.md` | โครงสร้างระบบและขอบเขต ตรงกับ `novel_engine` |
| `.agents/skills/novel-verify/references/features/*.md` | ขั้นตอนของเอเจนต์ต่อหนึ่งงาน ทุกคำสั่งรันได้จริง |
| `tests/test_engine_layout.py` | เทสต์โครงสร้าง: โฟลเดอร์นิยายไม่มีโค้ด ไม่มีแม่แบบ มี prompt สองไฟล์ |
| `tests/test_reports_layout.py` (ใหม่) | กฎว่ารายงานดิบไฟล์ใดอยู่ใน Git |
| `tests/test_guides.py` (ใหม่) | ลิงก์ในคู่มือชี้ไฟล์ที่มีจริง ไม่มีคำสั่งที่ถูกลบ ไม่มีคำสั่งแบบ Windows |
| `00_Assets/moonread_art/` (ใหม่) | ภาพแมว 4 ไฟล์ที่ย้ายมา |

## ข้อเท็จจริงที่คู่มือต้องตรง

ผู้ลงมือ Task 5 และ Task 6 ยืนยันแต่ละข้อกับโค้ดที่ commit ปัจจุบันก่อนเขียน และใส่ `ไฟล์:บรรทัด` ในรายงาน ข้อใดไม่ตรงกับโค้ด ให้เขียนตามโค้ดและรายงาน

| รหัส | ข้อเท็จจริง | เริ่มดูที่ |
| --- | --- | --- |
| F1 | ตอนถูกกักแล้วรอบรันไปต่อ เมื่อ: QA ไม่ผ่าน, การตรวจรูปแบบไม่ผ่าน, ขั้นเกลาเส้นทางสุดท้ายทิ้งเครื่องหมายละข้อความ `[...]` (คำตอบปฏิเสธทำให้ทั้งรอบหยุด — แก้หลังการตรวจทั้ง branch), Sentinel พบ blocker หรือ major | `novel_engine/run/chapter.py`, `run/batch.py`, `run/routes.py` |
| F2 | ทั้งรอบหยุด สถานะ `blocked` รหัสออก 2 เมื่อ: provider ล้มหลังเส้นทางสุดท้าย, ไม่มีไฟล์ชื่อตอนภาษาไทยหรือชื่อตอนขัดคลังศัพท์ที่อนุมัติ, ไม่มีต้นฉบับ, การเก็บคำศัพท์ล้มที่เส้นทางสุดท้าย | `run/batch.py`, `novel_engine/titles.py`, `source.py`, `run/glossary_terms.py` |
| F3 | QA ไปเส้นทางสำรองเมื่อผู้ตัดสินให้ FAIL ผลลัพธ์ใช้ไม่ได้ หรือ provider ล้ม ทั้งรอบหยุดเมื่อเส้นทางสุดท้ายล้มด้วย (แก้หลังการตรวจทั้ง branch) | `run/routes.py` |
| F4 | รอบที่มีตอนถูกกักออกด้วยรหัส 0 ตอนที่พักไว้ก่อนรอบหยุดยังผ่าน Sentinel และถูกส่งเข้า `05_Output` | `run/batch.py` |
| F5 | ไฟล์ชื่อตอนคือ `04_Work/<ตอน>/title.json` สร้างด้วย `translate-titles --range <ช่วง> [--run-id <รหัส>]` `--dry-run` และ `preflight` ไม่ตรวจไฟล์นี้ | `novel_engine/cli.py`, `title_tool.py`, `titles.py` |
| F6 | (แก้หลังการตรวจทั้ง branch: `--resume` ก็แทนไฟล์ใน `05_Output/` เช่นกัน และข้อมูลเข้ารวม `config.yaml`, `providers.yaml`, `style_profiles.yaml`, `RESEARCH_PROFILE.yaml`) รันซ้ำด้วยรหัสรอบใหม่ไม่ตรวจว่ามีผลเดิม ตอนที่ผ่านด่านจะแทนไฟล์ใน `05_Output/` รวมที่แก้ด้วยมือ `--resume` ใช้ checkpoint ที่ข้อมูลเข้าไม่เปลี่ยน ยกเว้น QA ที่ไม่ผ่านจะถูกตัดสินใหม่ ค่าแฮชครอบคลุมต้นฉบับ คลังศัพท์ทั้งคลัง ไฟล์น้ำเสียง และ prompt | `run/checkpoints.py`, `run/chapter.py` |
| F7 | อนุมัติคำศัพท์ด้วยการสร้างโน้ตใน `01_Glossary/` ที่มี `original_term`, `thai_term`, `category`, `status: approved` Sentinel ให้ความรุนแรงของคำที่หายตาม `category`: blocker = character, entity, title, system, skill, rank; major = organization, location, item, technique, event; ที่เหลือ minor ด่านไม่ผ่านเมื่อมี blocker หรือ major | `scripts/sentinel_quality_report.py`, `run/gate.py`, `prompts/lean/term_harvest.md` |
| F8 | หลักฐานของรอบอยู่ที่ `04_Work/_lean_runs/<รหัสรอบ>/`: `lean_run_report.json`, checkpoint รายตอน, `chapter_result.json`, `trace/` ไม่มีอะไรเขียน `06_Logs/run_ledger.jsonl` | `run/batch.py`, `run/checkpoints.py` |
| F9 | ตัวเลือกที่ `--help` แสดงแต่ถูกปฏิเสธ: `run` กับ `--input-file`, `--text`, `--adapter`, `--force`, `--style-profile`, `--stop-after`; `resume` กับ `--force`, `--until-chapter`, `--until-block` ตัวเลือกที่รับแต่ไม่มีผล: `run --title`, `resume --style-profile`, `resume --manual-action-mode` มีเฉพาะ `lean-run` ที่มี `--dry-run` ทุกคำสั่งต้องมี `--config` | `novel_engine/cli.py` |
| F10 | ตัวช่วยเรียก provider ถูกหาจาก repo ที่ไฟล์ตั้งค่าอยู่ ไม่ใช่จากที่ตั้งของโค้ดแกน | `novel_engine/config.py` |
| F11 | รายงาน Sentinel ใหม่ถูกเขียนลง `07_Reports/generated/<ปี-เดือน>/` ซึ่ง Git ไม่ติดตาม | `run/gate.py`, `scripts/sentinel_quality_report.py` |
| F12 | `init-novel` คัดลอก prompt ชื่อตอนสองไฟล์จาก `novel_engine/templates/prompts/` (หลัง Task 2) ค่า `--config` ให้เฉพาะการตั้งค่า provider รูปแบบ และขนาดชุด | `novel_engine/project_setup.py` |
| F13 | `preflight` ต้องการโฟลเดอร์ `.system`, `01_Glossary`, `03_Raw`, `04_Work`, `05_Output`, `06_Logs`, `07_Reports` และหยุดเมื่อ `RESEARCH_PROFILE.yaml` ยังไม่พร้อม | `novel_engine/preflight.py` |
| F14 | ทะเบียนมี 9 เรื่อง ทุกเรื่องตั้ง `pipeline_engine: lean` | `00_Config/novel_registry.json`, `.system/config.yaml` ของแต่ละเรื่อง |
| F15 | คำสั่ง `novel-pipeline` ต้องติดตั้งด้วย `pip install -e .` ก่อน ถ้าไม่ติดตั้ง ใช้ `python3 -m novel_engine` จากระดับบนสุดของ repo ด้วยอาร์กิวเมนต์เดียวกัน และต้องมี PyYAML | `pyproject.toml`, `novel_engine/__main__.py` |

---

### Task 1: ลบของตกค้างที่เป็นโค้ดและไฟล์ชี้ทาง

**Files:**
- Delete: `Deep Sea Embers/scripts/` (9 ไฟล์), `Horror Game Developers/scripts/` (4), `Infinite Regressor Stories/scripts/` (2), `Re Zero Watching Him Die Again and Again/scripts/` (1)
- Delete: `Deep Sea Embers/reader-web/README.md`, `Deep Sea Embers/reader-web/package.json`, `Deep Sea Embers/IMPLEMENT_PLAN.md`, `Deep Sea Embers/PROJECT_BRAIN.md`
- Delete: `scripts/verify_experiment_source_parity.py`, `tests/test_hgd_layout_scripts.py`
- Move (`git mv`): 4 ไฟล์ใน `Deep Sea Embers/reader-web/public/assets/` ไป `00_Assets/moonread_art/` ชื่อไฟล์เดิม
- Modify: `00_Assets/cover_art/20260616/README.md` บรรทัด 39, `tests/test_engine_layout.py`, `tests/test_engine_config.py`

**Interfaces:**
- Produces: โฟลเดอร์นิยายไม่มีไฟล์ `.py` Task 2 และ Task 6 อาศัยข้อนี้

- [ ] **Step 1: รายงานกฎที่มีเฉพาะในสำเนาตัวตรวจของ Deep Sea Embers**

เทียบ `Deep Sea Embers/scripts/check_output_quality_guardrails.py` กับ `scripts/check_output_quality_guardrails.py` แล้วเขียนลงรายงานของ Task: คำหรือรูปแบบที่สำเนาตรวจแต่ไฟล์ระดับบนสุดไม่ตรวจ พร้อมตอนที่กฎนั้นใช้ และความต่างของขอบเขตที่ตรวจ ไม่แก้ไฟล์ระดับบนสุด

- [ ] **Step 2: เขียนเทสต์ที่ยังไม่ผ่าน**

ใน `tests/test_engine_layout.py`:

```python
def test_novel_folders_hold_no_code(self):
    registry = json.loads((ROOT / "00_Config/novel_registry.json").read_text(encoding="utf-8"))
    folders = [novel["folder"] for novel in registry["novels"]]
    self.assertEqual(len(folders), 9)
    listed = subprocess.run(["git", "ls-files", "-z", "--", *folders], cwd=ROOT,
                            capture_output=True, check=True).stdout.decode("utf-8").split("\0")
    code = [name for name in listed if name.endswith((".py", ".sh", ".mjs", ".js", ".ts", "package.json"))]
    self.assertEqual(code, [])
    self.assertEqual([name for name in listed if "/reader-web/" in name or "/scripts/" in name], [])
```

ใน `tests/test_engine_config.py` เพิ่มในเทสต์ `test_every_registered_novel_loads_and_its_helpers_exist` (หรือเทสต์ใหม่ข้างกัน ถ้าเทสต์เดิมวนไม่ครบเก้าเรื่อง): ทุกตัวช่วย `.py` ที่การตั้งค่าของทั้งเก้าเรื่องอ้าง ต้องมี `Path(token).parent == ROOT / "scripts"`

- [ ] **Step 3: รันให้เห็นว่าไม่ผ่าน**

Run: `python3 -m unittest tests.test_engine_layout tests.test_engine_config -b`
Expected: เทสต์ใหม่ทั้งสองข้อ FAIL โดยระบุไฟล์ใน `Deep Sea Embers/scripts/` และตัวช่วยที่ชี้เข้าโฟลเดอร์นิยาย

- [ ] **Step 4: ลบและย้ายตามรายการ Files**

แก้ `00_Assets/cover_art/20260616/README.md:39` จาก `reader-web/public/images/` เป็น `MoonRead/public/images/` ไม่มีการแก้อื่นในไฟล์นั้น

- [ ] **Step 5: รันคำสั่งตรวจทั้งสาม**

Expected: ผ่านทั้งหมด จำนวนเทสต์ลดลง 2 ข้อจาก `tests/test_hgd_layout_scripts.py` และเพิ่มขึ้นตามเทสต์ใหม่ รายงานต้องระบุตัวเลขก่อนและหลัง

- [ ] **Step 6: Commit**

```bash
git add -A && git commit -m "Delete leftover scripts and pointer files from the novel folders"
```

### Task 2: ลบสำเนาแม่แบบและ prompt รายเรื่องที่ไม่มีอะไรอ่าน

**Files:**
- Delete: `<เรื่อง>/00_Templates/` ของทั้งเก้าเรื่อง (72 ไฟล์)
- Delete: ไฟล์ใน `<เรื่อง>/prompts/` ทุกไฟล์ยกเว้น `title_literal_translation.md` และ `title_refinement.md` (60 ไฟล์ เหลือ 18)
- Delete: `novel_engine/templates/00_Templates/` (6 ไฟล์) และไฟล์ใน `novel_engine/templates/prompts/` ทุกไฟล์ยกเว้นสองไฟล์ชื่อตอน (7 ไฟล์)
- Modify: `novel_engine/project_setup.py`
- Modify: `novel_engine/stages/translate.py`, `novel_engine/stages/refine.py`, `novel_engine/stages/qa.py`
- Modify: `tests/test_engine_layout.py`, `tests/test_engine_setup.py`, เทสต์ที่เรียกสามฟังก์ชันขั้นแปลโดยไม่ส่งที่เก็บ prompt
- Modify: `.agents/skills/novel-verify/references/features/preflight-status-recovery.md` บรรทัดที่อ้าง `00_Templates/Recovery-Drill-Checklist.md`

**Interfaces:**
- Produces: `run_literal_translation_stage`, `run_refine_stage`, `run_qa_stage` รับ `prompt_store: PromptStore` เป็นอาร์กิวเมนต์แบบระบุชื่อที่ต้องส่งเสมอ ไม่มีค่าเริ่มต้น
- Produces: `initialize_novel_project` สร้าง `<เรื่อง>/prompts/` ที่มีสองไฟล์ชื่อตอน และไม่สร้าง `<เรื่อง>/00_Templates/` ชื่อฟังก์ชัน พารามิเตอร์ และค่าที่คืนไม่เปลี่ยน

- [ ] **Step 1: เขียนเทสต์ที่ยังไม่ผ่าน**

ใน `tests/test_engine_layout.py`:

```python
def test_novel_folders_keep_only_the_title_prompts(self):
    registry = json.loads((ROOT / "00_Config/novel_registry.json").read_text(encoding="utf-8"))
    for novel in registry["novels"]:
        listed = subprocess.run(["git", "ls-files", "-z", "--", novel["folder"]], cwd=ROOT,
                                capture_output=True, check=True).stdout.decode("utf-8").split("\0")
        prompts = sorted(Path(name).name for name in listed if "/prompts/" in name)
        with self.subTest(novel["folder"]):
            self.assertEqual(prompts, ["title_literal_translation.md", "title_refinement.md"])
            self.assertEqual([name for name in listed if "/00_Templates/" in name], [])

def test_only_the_title_tool_reads_a_novels_own_prompts(self):
    engine = ROOT / "novel_engine"
    readers = sorted(path.relative_to(engine).as_posix() for path in engine.rglob("*.py")
                     if "workspace.prompts" in path.read_text(encoding="utf-8"))
    self.assertEqual(readers, ["title_tool.py"])

def test_stages_require_a_prompt_store(self):
    for stage in (run_literal_translation_stage, run_refine_stage, run_qa_stage):
        parameter = inspect.signature(stage).parameters["prompt_store"]
        self.assertIs(parameter.default, inspect.Parameter.empty, stage.__name__)
```

ใน `tests/test_engine_setup.py` แก้สามเทสต์ให้ยืนยันพฤติกรรมใหม่:

```python
# test_new_novel_gets_the_engine_templates
self.assertEqual(sorted(path.name for path in (target / "prompts").iterdir()),
                 ["title_literal_translation.md", "title_refinement.md"])
self.assertEqual(tree_digest(target / "prompts"), tree_digest(ROOT / "novel_engine/templates/prompts"))
self.assertFalse((target / "00_Templates").exists())

# test_a_missing_template_folder_is_an_error_before_anything_is_written
# วนเฉพาะ "prompts" ข้อความผิดพลาดและการไม่สร้างโฟลเดอร์ปลายทางคงเดิม

# InventedTemplateSetupTests: รายการไฟล์ที่ต้องมี
("NOVEL_PROFILE.yaml", "RESEARCH_PROFILE.yaml", ".system/config.yaml", ".system/providers.yaml",
 "prompts/title_literal_translation.md", "prompts/title_refinement.md")
# และยืนยันว่า (target_root / "00_Templates") ไม่มี
```

- [ ] **Step 2: รันให้เห็นว่าไม่ผ่าน**

Run: `python3 -m unittest tests.test_engine_layout tests.test_engine_setup -b`
Expected: สามข้อใหม่ใน `test_engine_layout` และสามข้อที่แก้ใน `test_engine_setup` FAIL

- [ ] **Step 3: ให้ `init-novel` สร้างเฉพาะ prompt ชื่อตอน**

ลบ 13 ไฟล์จาก `novel_engine/templates/` ตามรายการ Files และให้ `initialize_novel_project` ใน `novel_engine/project_setup.py` ตรวจและคัดลอกเฉพาะโฟลเดอร์ `prompts` ก่อนลบ ยืนยันว่าเนื้อหาของสองไฟล์ชื่อตอนใน `novel_engine/templates/prompts/` ไม่ถูกแก้ และค้นว่าไม่มีโค้ดหรือเทสต์อื่นอ่านไฟล์ที่ลบ ถ้ามี ให้หยุดและรายงาน ไม่แตะ `prompts/lean/` ซึ่งเป็น prompt ที่การแปลใช้จริง

- [ ] **Step 4: ให้สามฟังก์ชันขั้นแปลรับ `prompt_store` เสมอ**

ลบค่าเริ่มต้น `None` และบรรทัด `prompt_store = prompt_store or PromptStore(config.workspace.prompts)` ในทั้งสามไฟล์ ไม่มีการแก้อื่นในฟังก์ชัน เทสต์ใดที่เรียกโดยไม่ส่ง ให้ส่ง `PromptStore` ของโฟลเดอร์ที่เทสต์นั้นสร้างเอง ค่าที่เทสต์ยืนยันต้องไม่เปลี่ยน ห้ามแก้ `tests/golden/old_engine_values.json`

- [ ] **Step 5: ลบไฟล์ในโฟลเดอร์นิยายตามรายการ**

ลบบรรทัดใน `test_new_novel_gets_the_engine_templates` ที่เทียบกับโฟลเดอร์ของ `Deep Sea Embers` เพราะหลังลบ สองฝั่งมีไฟล์ชุดเดียวกันได้ และการเทียบนั้นไม่พิสูจน์อะไรแล้ว

- [ ] **Step 6: แก้คู่มือย่อยหนึ่งบรรทัด**

ใน `preflight-status-recovery.md` ลบประโยคที่ให้ใช้ `00_Templates/Recovery-Drill-Checklist.md` ของเรื่อง ประโยคถัดไปเรื่องการตรวจประวัติ Git และการกู้คืนเมื่อเจ้าของอนุมัติคงไว้

- [ ] **Step 7: รันคำสั่งตรวจทั้งสาม แล้ว Commit**

```bash
git add -A && git commit -m "Delete template copies and prompts nothing reads, and stop creating them for a new novel"
```

### Task 3: ถอดรายงาน Sentinel ดิบที่ไม่ถูกอ้างถึง

**Files:**
- Create: `tests/test_reports_layout.py`
- Delete (`git rm`): 1,186 ไฟล์ใน `07_Reports/` ระดับบนสุด
- Modify: `scripts/verify.py` (ค่า `HISTORY` และตัวเลขในคอมเมนต์เท่านั้น), `07_Reports/README.md`, `tests/test_workspace_health.py`

**Interfaces:**
- Produces: `tests/test_reports_layout.py` มี `RAW_REPORT` (รูปแบบชื่อไฟล์), `tracked_raw_reports(root: Path) -> list[str]` (เส้นทางของรายงานดิบที่ Git ติดตามใน `07_Reports/` ระดับบนสุด) และ `cited_stems(root: Path) -> set[str]` (ชื่อไม่รวมนามสกุลของรายงานดิบที่ถูกอ้าง) ผู้คุมใช้สองฟังก์ชันนี้ตอนคัดลอกสำเนาลงเครื่อง

**กฎ**

- รายงานดิบ = ไฟล์ที่ชื่อตรงกับ `^sentinel_quality_.*_\d{8}_\d{6}(_\d+)?\.(md|json)$` และอยู่ใน `07_Reports/` ระดับบนสุดโดยตรง
- ไฟล์ที่นับเป็นผู้อ้าง = ไฟล์ข้อความที่ Git ติดตามทุกไฟล์ ยกเว้นรายงานดิบเอง ไฟล์ใต้ `docs/superpowers/` และไฟล์ใต้ `MoonRead/content/`
- คำอ้าง = ข้อความที่ตรงกับ `sentinel_quality_[A-Za-z0-9_.\-*]+` ในไฟล์ผู้อ้าง
- รายงานดิบคงอยู่ใน Git เมื่อชื่อไม่รวมนามสกุลของมันเท่ากับคำอ้าง หรือคำอ้างขึ้นต้นด้วยชื่อนั้นตามด้วยจุด หรือคำอ้างที่มี `*` จับคู่กับชื่อไฟล์ได้ (ทั้งแบบตรงตัวและแบบเติม `*` ต่อท้าย) กฎนี้ทำให้ `.md` และ `.json` ของรอบเดียวกันอยู่หรือไปด้วยกัน

**ค่าที่ต้องได้ที่ `9ea2a76`:** รายงานดิบระดับบนสุด 1,344 ไฟล์ คงไว้ 158 ไฟล์ (79 คู่) ถอด 1,186 ไฟล์ ชุดไฟล์ที่ `scripts/verify.py` ผูกค่าแฮชลดจาก 376 เหลือ 126 ถ้าได้ตัวเลขอื่น ให้หยุดและรายงาน

- [ ] **Step 1: เขียนเทสต์ที่ยังไม่ผ่าน**

`tests/test_reports_layout.py`:

```python
class RawReportTests(unittest.TestCase):
    def test_every_tracked_raw_report_at_the_top_level_is_cited(self):
        raw = tracked_raw_reports(ROOT)
        cited = cited_stems(ROOT)  # อ่านไฟล์ที่ Git ติดตามทั้งหมดหนึ่งรอบ เรียกครั้งเดียวต่อเทสต์
        uncited = sorted(name for name in raw if Path(name).stem not in cited)
        self.assertEqual(uncited, [])
        self.assertEqual(len(raw), 158)

    def test_kept_reports_come_in_pairs(self):
        stems = Counter(Path(name).stem for name in tracked_raw_reports(ROOT))
        self.assertEqual({stem for stem, count in stems.items() if count != 2}, set())

    def test_a_wildcard_citation_keeps_every_match(self):
        # สร้าง repo ชั่วคราว: รายงานดิบสองคู่ และไฟล์หนึ่งที่อ้าง sentinel_quality_a_*
        # cited_stems ต้องคืนทั้งสองชื่อ และไม่คืนคู่ที่สามที่ไม่มีใครอ้าง
```

ใน `tests/test_workspace_health.py` เพิ่มหนึ่งข้อ: `report_index` ของ repo ชั่วคราวที่มีรายงานเฉพาะใต้ `07_Reports/archive/sentinel-raw/` ต้องคืน `matching_files` เท่าจำนวนไฟล์ที่วาง

- [ ] **Step 2: รันให้เห็นว่าไม่ผ่าน**

Run: `python3 -m unittest tests.test_reports_layout -b`
Expected: ข้อแรก FAIL ด้วยรายการ 1,186 ชื่อ และจำนวน 1,344

- [ ] **Step 3: บันทึกชุดไฟล์ที่ผูกค่าแฮชก่อนถอด**

ก่อน `git rm` ให้คำนวณระเบียนของทั้ง 376 ไฟล์ด้วยตรรกะเดียวกับ `path_errors` ใน `scripts/verify.py` (เส้นทาง, ไบต์ศูนย์, SHA-256 ของเนื้อหาที่แปลง CRLF เป็น LF) แล้วเก็บไว้ในไฟล์นอก Git

- [ ] **Step 4: ถอดไฟล์**

`git rm` ทุกไฟล์ที่ Step 1 รายงานว่าไม่มีใครอ้าง ไม่แตะไฟล์อื่นใน `07_Reports/`

- [ ] **Step 5: คำนวณ `HISTORY` ใหม่และพิสูจน์ว่าไฟล์ที่เหลือไม่เปลี่ยน**

คำนวณระเบียนชุดใหม่ รายงานของ Task ต้องแสดง: ชุดใหม่มี 126 ระเบียน ทุกระเบียนอยู่ในชุดเดิมจาก Step 3 และ 250 ระเบียนที่หายไปเป็นไฟล์ที่ถอดใน Step 4 ทั้งหมด จากนั้นแก้ค่า `HISTORY` และเปลี่ยน `376` ในคอมเมนต์เป็น `126` ไม่มีการแก้อื่นใน `scripts/verify.py`

- [ ] **Step 6: เขียน `07_Reports/README.md` ใหม่**

ต้องบอก: รายงาน Sentinel ดิบที่ไม่มีไฟล์ใดอ้างถึงถูกถอดออกจาก Git ที่ commit ถัดจาก `9ea2a76` สำเนาในเครื่องอยู่ที่ `07_Reports/archive/sentinel-raw/` ซึ่ง Git ไม่ติดตาม และดูจากประวัติได้ด้วย `git show 9ea2a76:07_Reports/<ชื่อไฟล์>` รายงานดิบที่ถูกอ้างเป็นหลักฐานยังอยู่ที่ตำแหน่งเดิม รายงานใหม่ไปที่ `generated/<เดือน>/` ตัวอย่างคำสั่งใช้รั้ว `bash` ประโยคเดิมเรื่อง `status`, `quality` และข้อจำกัดของตัวเลขในรายงานเก่าคงไว้ ลบประโยค "Nothing is deleted or silently archived by this repair"

- [ ] **Step 7: รันคำสั่งตรวจทั้งสาม และ `python3 scripts/verify.py`**

Expected: ผ่านทั้งหมด `scripts/verify.py` ต้องการ `MoonRead/node_modules` ถ้า worktree ไม่มี ให้รายงานว่าขั้น MoonRead ไม่ได้รัน ผู้คุมจะรันเอง

- [ ] **Step 8: Commit**

```bash
git add -A && git commit -m "Stop tracking raw Sentinel reports that nothing cites"
```

### Task 4: เก็บกวาดสามจุดในแกนและตัวตรวจรวม

**Files:**
- Modify: `novel_engine/cli.py` (`cmd_translate_titles`), `novel_engine/types.py`, `scripts/verify.py`
- Test: `tests/test_engine_cli.py`, `tests/test_engine_config.py`

**Interfaces:**
- Produces: `cmd_translate_titles` คืน 1 และพิมพ์ `[ERROR] Title translation failed: <ข้อความ>` ลง stderr เมื่อเกิดข้อผิดพลาด รูปเดียวกับ `cmd_lean_run`

- [ ] **Step 1: เขียนเทสต์ที่ยังไม่ผ่าน**

```python
def test_translate_titles_reports_a_bad_range_without_a_traceback(self):
    # เรียก main(["--config", <การตั้งค่าของเรื่องในเทสต์>, "translate-titles", "--range", "chX"])
    # ยืนยัน: คืน 1, stderr ขึ้นต้นด้วย "[ERROR] Title translation failed: ", stderr ไม่มีคำว่า "Traceback"

def test_translate_titles_reports_a_missing_source_without_a_traceback(self):
    # ช่วงตอนถูกต้อง แต่ไม่มีต้นฉบับของตอนนั้น: ผลแบบเดียวกัน และไม่มีการเรียก provider
```

- [ ] **Step 2: รันให้เห็นว่าไม่ผ่าน** (คาดว่าข้อผิดพลาดหลุดออกมาเป็น exception)

- [ ] **Step 3: ครอบ `cmd_translate_titles` ด้วย `try`/`except Exception` แบบเดียวกับ `cmd_lean_run`**

- [ ] **Step 4: ลบเมทอดที่ไม่มีผู้เรียก**

ลบ `AppConfig.ensure_translation_ready`, `ExecutionPolicy.pre_qa_blocks_runtime` และ `ExecutionPolicy.cache_skips_runtime` จาก `novel_engine/types.py` และลบสองบรรทัดยืนยันใน `tests/test_engine_config.py` ที่เรียกสองเมทอดหลัง ก่อนลบ ค้นทั้ง repo ว่าไม่มีผู้เรียกอื่น และค้น `tests/golden/old_engine_values.json` ว่าไม่มีค่าใดมาจากสามเมทอดนี้ ถ้ามี ให้หยุดและรายงาน ช่องการตั้งค่าที่เมทอดเหล่านี้อ่านคงไว้

- [ ] **Step 5: `scripts/verify.py` เรียก `npm` เสมอ**

แทน `'npm.cmd' if os.name == 'nt' else 'npm'` ด้วย `'npm'` ไม่มีการแก้อื่น

- [ ] **Step 6: รันคำสั่งตรวจทั้งสาม แล้ว Commit**

```bash
git add -A && git commit -m "Report title-translation mistakes in one line and drop three unused methods"
```

### Task 5: คู่มือสั่งงานและเอกสารสถาปัตยกรรมใน `docs/`

**Files:**
- Create: `docs/operator-guide.md`, `docs/architecture.md`, `tests/test_guides.py`
- Delete: `NOVEL_OPERATOR_GUIDE.md`, `ARCHITECTURE.md`
- Modify: `README.md`, `.gitattributes`, `tests/test_engine_layout.py` (ย้ายเทสต์คู่มือไป `tests/test_guides.py`), ไฟล์ใน `.agents/skills/` เฉพาะบรรทัดที่อ้างชื่อคู่มือเดิม

**Interfaces:**
- Produces: `tests/test_guides.py` มี `GUIDES` (รายการไฟล์คู่มือ) และ `GONE` (คำที่ห้ามมี) Task 6 และ Task 7 เพิ่มไฟล์เข้า `GUIDES`
- Produces: หัวข้อของ `docs/operator-guide.md` ตามรายการด้านล่าง คู่มือย่อยอ้างด้วยชื่อหัวข้อ ไม่อ้างด้วยเลข

**หัวข้อของ `docs/operator-guide.md`** (ไทย ไม่เกิน 230 บรรทัด คำสั่งทุกคำสั่งอยู่ในรั้ว `bash`):

1. `ภาพรวม`: เลือกเรื่องด้วย `--config` เสมอ, ขั้นตอน Lean หนึ่งย่อหน้า, สองรูปของคำสั่ง (F15)
2. `แปลต่อ`: ลำดับ `translate-titles` → `lean-run --dry-run` → `lean-run` → `status`; ขนาดชุด 5 ตอน; อะไรกักหนึ่งตอนและอะไรหยุดทั้งรอบ (F1 ถึง F5); หลักฐานของรอบอยู่ที่ไหน (F8)
3. `ซ่อมตอน`: หาสาเหตุก่อน, รันซ้ำทำอะไรและไม่ทำอะไร (F6), จำกัดสองรอบ
4. `ตั้งเรื่องใหม่`: `init-novel` (F12), ดึงต้นฉบับ, ไฟล์น้ำเสียง, `preflight` (F13), ชุดนำร่อง
5. `เผยแพร่ MoonRead`: `publish:verify`, ตัวแปร `SENTINEL_NOVEL` และ `SENTINEL_CHAPTERS`, ต้องได้สิทธิ์เผยแพร่แยก
6. `ตรวจคุณภาพ`: ตัวตรวจผลแปล, Sentinel, การสุ่มอ่าน, ที่อยู่ของรายงาน (F11)
7. `คำศัพท์`: คำที่เก็บได้เป็นข้อเสนอ, วิธีอนุมัติ, ผลของ `category` (F7)
8. `โมเดลและเส้นทาง`: ยกตารางและข้อความจากหัวข้อ "โมเดล OpenCode Go ที่เลือกใช้" ของคู่มือเดิมมาโดยไม่เปลี่ยนชื่อโมเดลหรือระดับ reasoning
9. `ตัวเลือกที่ใช้ไม่ได้`: ตารางจาก F9
10. `ข้อความสั่งงานสำเร็จรูป`: แปลต่อ ซ่อมตอน ตั้งเรื่องใหม่ จากคู่มือเดิม แก้ข้อความ "หยุดเมื่อ QA ไม่ผ่าน" ให้ตรง F1 และ F2

ข้อความที่ต้องไม่มี: ให้หยุดทั้งรอบเมื่อ QA ไม่ผ่านหรือ Sentinel พบปัญหา, `powershell`, เส้นทาง `novel_pipeline`, การอ้าง ledger เป็นสถานะของรอบ

**`docs/architecture.md`** (อังกฤษ ไม่เกิน 150 บรรทัด): คงโครงแปดหัวข้อของไฟล์เดิม และแก้ให้ตรงโค้ด:

- แกนคือ `novel_engine/`; มีคำสั่งแปดคำสั่ง; ตัวเล่นซ้ำ `novel_engine/replay/` และหน้าที่ของชุดอ้างอิง
- หัวข้อ Lean: ใส่ F1 ถึง F6 และ F8 แทนประโยคที่ว่า provider ล้มแล้วกักหนึ่งตอน และประโยคที่ว่า QA ใช้เส้นทางสำรองทุกกรณี
- ลบ: คำอธิบายคำสั่งรายขั้นของเครื่องเดิม, `pipeline.py`, ตัวเชื่อมใน `Deep Sea Embers/novel_pipeline/`, ledger ในฐานะสถานะของรอบ
- โฟลเดอร์นิยายมีอะไรหลัง Task 1 และ Task 2; ตัวช่วย provider อยู่ที่ `scripts/` ระดับบนสุดเท่านั้น (F10); `scripts/openrouter_provider_shim.py` คงอยู่เพราะการตั้งค่ายังอ้างถึง และไม่มีขั้นตอนใดใช้
- หัวข้อข้อจำกัดจากรอบก่อน (หัวข้อ 8 เดิม) คงข้อความเดิม แก้เฉพาะลิงก์ไป `07_Reports/` ให้ถูกจากตำแหน่งใหม่

- [ ] **Step 1: เขียนเทสต์ที่ยังไม่ผ่าน**

`tests/test_guides.py`:

```python
GUIDES = [ROOT / "README.md", ROOT / "docs/operator-guide.md", ROOT / "docs/architecture.md",
          *sorted((ROOT / ".agents" / "skills").rglob("*.md"))]
GONE = ("novel_pipeline", "inspect-block", "rerun-block", "scan-terms", "approve-terms", "test_translation.py",
        "novel_engine.cli", "NOVEL_OPERATOR_GUIDE", "ARCHITECTURE.md", "reader-web", "Recovery-Drill-Checklist",
        "Worker-Bounded-Batch-Prompt", "powershell", "npm.cmd", "npx.cmd", "$env:")
LINK = re.compile(r"\[[^\]]*\]\(([^)#\s]+)(?:#[^)]*)?\)")

class GuideTests(unittest.TestCase):
    def test_guides_name_nothing_that_is_gone(self):
        found = [(path.relative_to(ROOT).as_posix(), word) for path in GUIDES
                 for word in GONE if word in path.read_text(encoding="utf-8")]
        self.assertEqual(found, [])

    def test_relative_links_point_at_tracked_files(self):
        broken = []
        for path in GUIDES:
            for target in LINK.findall(path.read_text(encoding="utf-8")):
                if "://" in target or target.startswith("mailto:"):
                    continue
                if not (path.parent / target).resolve().exists():
                    broken.append((path.relative_to(ROOT).as_posix(), target))
        self.assertEqual(broken, [])

    def test_the_operator_guide_covers_what_stops_a_run(self):
        text = (ROOT / "docs/operator-guide.md").read_text(encoding="utf-8")
        for needed in ("translate-titles", "title.json", "lean_run_report.json", "python3 -m novel_engine",
                       "status: approved", "--dry-run"):
            self.assertIn(needed, text)

    def test_every_guide_path_in_backticks_exists(self):
        # ข้อความในเครื่องหมาย ` ที่ขึ้นต้นด้วย docs/, scripts/, tests/, novel_engine/, prompts/, .agents/, 00_Config/
        # และไม่มี <, *, หรือช่องว่าง ต้องเป็นไฟล์หรือโฟลเดอร์ที่มีจริง
```

ลบ `test_guides_do_not_point_at_the_old_engine` จาก `tests/test_engine_layout.py` เพราะข้อแรกข้างบนครอบคลุมและกว้างกว่า

- [ ] **Step 2: รันให้เห็นว่าไม่ผ่าน** (ไฟล์ใน `docs/` ยังไม่มี)

- [ ] **Step 3: ยืนยัน F1 ถึง F15 กับโค้ด** แล้วบันทึก `ไฟล์:บรรทัด` ของแต่ละข้อในรายงาน

- [ ] **Step 4: เขียนสองไฟล์ ลบสองไฟล์เดิม**

- [ ] **Step 5: แก้ผู้อ้าง**

`README.md` ลิงก์คู่มือสั่งงานชี้ `docs/operator-guide.md`; `.gitattributes` บรรทัด 2 เป็น `/docs/architecture.md text eol=lf`; ในไฟล์ใต้ `.agents/skills/` เปลี่ยนเฉพาะชื่อและเส้นทางของสองคู่มือ และเปลี่ยนการอ้าง "§เลข" เป็นชื่อหัวข้อใหม่ ใน `features/moonread-publish.md` เปลี่ยน `npm.cmd` เป็น `npm` และตัวอย่างตั้งตัวแปรแบบ `$env:` เป็นแบบ zsh ด้วย เพราะเทสต์ของ Task นี้จับสองคำนั้น เนื้อหาอื่นของไฟล์เหล่านั้นเป็นงานของ Task 6

- [ ] **Step 6: รันคำสั่งตรวจทั้งสาม แล้ว Commit**

```bash
git add -A && git commit -m "Rewrite the operator guide and the architecture document under docs/"
```

### Task 6: คู่มือย่อยของเอเจนต์ และคู่มืออื่นที่ยังผิด

**Files:**
- Modify: ทุกไฟล์ใน `.agents/skills/novel-verify/` และ `.agents/skills/novel-translation-repair/SKILL.md`
- Modify: `HERDR_WORKER_PROTOCOL.md`, `RESEARCH_LOG_FORMAT.md`, `MoonRead/README.md`, `00_Config/language_playbooks/chinese_to_thai.md`
- Delete: `Deep Sea Embers/NOVEL_SETUP_PLAYBOOK.md`, `FETCH_ADAPTER_PLAYBOOK.md`, `RESEARCH_PROFILE_PLAYBOOK.md`, `Deep Sea Embers/skills/` (4 ไฟล์)
- Modify: `tests/test_guides.py` (เพิ่มไฟล์เข้า `GUIDES`)

**Interfaces:**
- Consumes: `GUIDES`, `GONE` จาก Task 5 และหัวข้อของ `docs/operator-guide.md`

- [ ] **Step 1: ขยายเทสต์ให้ไม่ผ่าน**

เพิ่ม `HERDR_WORKER_PROTOCOL.md`, `MoonRead/README.md` และ `00_Config/language_playbooks/chinese_to_thai.md` เข้า `GUIDES` ส่วน `RESEARCH_LOG_FORMAT.md` ตรวจเฉพาะสี่คำของ Windows (`powershell`, `npm.cmd`, `npx.cmd`, `$env:`) ด้วยเทสต์ `test_the_research_log_format_has_no_windows_commands` เพราะตัวอย่างชื่อโครงการ `novel_pipeline` ในไฟล์นั้นคือชื่อที่บันทึกวิจัย 33 ไฟล์ใช้อยู่ และต้องคงไว้ เพิ่มเทสต์:

```python
def test_skill_guides_do_not_describe_the_old_engine(self):
    skills = sorted((ROOT / ".agents" / "skills").rglob("*.md"))
    gone = ("report recovery-drill", "report provider-usage", "report glossary", "ledger",
            "failed block", "--manual-action-mode", "All six configs", "earliest stage")
    found = [(path.relative_to(ROOT).as_posix(), word) for path in skills
             for word in gone if word in path.read_text(encoding="utf-8")]
    self.assertEqual(found, [])

def test_batch_guide_names_the_title_command(self):
    text = (ROOT / ".agents/skills/novel-verify/references/features/translate-batch.md").read_text(encoding="utf-8")
    self.assertIn("translate-titles", text)
```

- [ ] **Step 2: รันให้เห็นว่าไม่ผ่าน**

- [ ] **Step 3: แก้ไฟล์ใน `.agents/skills/`**

| ไฟล์ | สิ่งที่ต้องเป็นจริงหลังแก้ |
| --- | --- |
| `novel-translation-repair/SKILL.md` | ไม่อ้าง ledger, block ที่ล้ม หรือการรันซ้ำรายขั้น ขั้นซ่อมคือ: หาสาเหตุจากหลักฐานของรอบ (F8), แก้สาเหตุ, รันซ้ำทั้งตอนด้วยรหัสรอบใหม่หรือ `--resume` (F6), ตรวจด่าน คงกฎสองรอบและตารางอาการไว้ |
| `novel-verify/SKILL.md` | กฎหยุดและกักตรง F1 และ F2 อ้าง `docs/operator-guide.md` |
| `features/README.md` | รายการงานตรงกับไฟล์ที่มี บรรทัดคำศัพท์ไม่พูดถึงคำสั่งอนุมัติ |
| `features/translate-batch.md` | มี `translate-titles` ก่อน `lean-run`, บอกว่าไม่มีไฟล์ชื่อตอนแล้วทั้งรอบหยุด (F2), โฟลเดอร์ที่ต้องมีครบเจ็ด (F13), ประโยค QA ตรง F1 และ F3 |
| `features/repair-chapter.md`, `features/glossary.md` | คงเนื้อหาที่แก้ใน PR #39 เพิ่มผลของ `category` (F7) ใน `glossary.md` |
| `features/quality-gates.md` | บรรทัดที่ว่า Sentinel พบ blocker หรือ major แล้วให้หยุด เปลี่ยนเป็น: ตอนนั้นถูกกัก รอบไปต่อ ห้ามรันซ้ำจนกว่าจะหาสาเหตุ |
| `features/preflight-status-recovery.md` | ตัวอย่าง `resume` ไม่มี `--manual-action-mode` |
| `features/provider-routing.md` | บรรทัดเทสต์มี `tests.test_engine_routes`; "All six configs" เป็นเก้าเรื่อง (F14) |
| `features/new-novel-setup.md` | บรรยาย `init-novel` ตาม F12 และเพิ่มสามหัวข้อสั้นจาก playbook ของ Deep Sea Embers: สิ่งที่ตรวจหลังสร้างโครงและหลังดึงตอนแรก, สัญญาของตัวเชื่อมเว็บใหม่ (อยู่ที่ `novel_engine/adapters/`, ต้องคืนสารบัญและเนื้อหา, ตรวจการเข้ารหัส, ลงทะเบียน), สถานะของ `RESEARCH_PROFILE.yaml` ที่ทำให้ `preflight` หยุด ทุกข้อยืนยันกับโค้ดก่อนเขียน |
| `features/moonread-publish.md` | ไม่มีคำว่า PowerShell หรือ Windows ในข้อความ (คำสั่งแก้แล้วใน Task 5) |

- [ ] **Step 4: แก้คู่มืออื่น**

- `HERDR_WORKER_PROTOCOL.md`: ประโยคที่ว่า provider ล้มเฉพาะตอนแล้วไปต่อได้ แก้ให้ตรง F2; ช่วงที่ซองงานประกาศเป็นช่วงตอน ไม่มีช่วง block หรือขั้น; ผู้ตรวจตรวจหลักฐานของรอบ (F8) แทน ledger ไม่มีการแก้อื่น
- `RESEARCH_LOG_FORMAT.md`: รั้วคำสั่งและตัวอย่างเป็น `bash`; ตัวอย่างชื่อโครงการ `novel_pipeline` คงไว้; `cd (git rev-parse --show-toplevel)` เป็น `cd "$(git rev-parse --show-toplevel)"` ไม่แก้ข้อความเรื่องการ push ซึ่งขัดกับ `AGENTS.md` ให้รายงานแทน
- `MoonRead/README.md`: `npm.cmd` เป็น `npm`, `npx.cmd` เป็น `npx`, รั้วเป็น `bash`; ในหัวข้อเผยแพร่ เพิ่มหนึ่งประโยคชี้ไป `publish:verify` และคู่มือย่อย `moonread-publish.md` ไม่มีการแก้อื่น
- `chinese_to_thai.md`: บรรทัดที่ต้องมีไฟล์ชื่อตอนให้ระบุคำสั่ง `translate-titles`; "before glossary scan" และ "rerun from the earliest broken stage" แก้ให้ตรงขั้นตอน Lean (F6)

- [ ] **Step 5: ลบ playbook และ skill ของ Deep Sea Embers**

รายงานของ Task ต้องมีตาราง: หัวข้อของแต่ละไฟล์ที่ลบ และไปอยู่ที่ไหน (ชื่อไฟล์กับหัวข้อ) หรือ "ไม่ยกมา เพราะบรรยายเครื่องเดิม"

- [ ] **Step 6: รันคำสั่งตรวจทั้งสาม แล้ว Commit**

```bash
git add -A && git commit -m "Bring the agent guides in line with the engine and delete the old playbooks"
```

### Task 7: `AGENTS.md`

**Files:**
- Modify: `AGENTS.md`, `tests/test_guides.py`

แก้สามจุดเท่านั้น เอกสารออกแบบจำกัดไว้ที่ลิงก์และชื่อคำสั่ง:

- บรรทัด 11: `` `novel_pipeline/` is the shared Python engine. `` เป็น `` `novel_engine/` is the shared Python engine. ``
- บรรทัด 15: `` `ARCHITECTURE.md` `` เป็น `` `docs/architecture.md` `` และ `` `NOVEL_OPERATOR_GUIDE.md` `` เป็น `` `docs/operator-guide.md` ``

- [ ] **Step 1: เพิ่ม `AGENTS.md` เข้า `GUIDES` แล้วรันให้เห็นว่าไม่ผ่าน** (คำว่า `novel_pipeline`, `ARCHITECTURE.md`, `NOVEL_OPERATOR_GUIDE`)
- [ ] **Step 2: แก้สามจุด** ประโยคเรื่อง `06_Logs/run_ledger.jsonl` ในบรรทัด 28 ไม่แก้ ให้รายงานว่าไม่มีอะไรเขียนไฟล์นั้น
- [ ] **Step 3: รันคำสั่งตรวจทั้งสาม แล้ว Commit**

```bash
git add -A && git commit -m "Point the agent rules at the new engine and the guides under docs/"
```

---

## การตรวจปิดท้ายโดยผู้คุม

1. `python3 scripts/verify.py` ผ่านที่ commit สุดท้าย (ผูก `MoonRead/node_modules` จาก checkout หลักระหว่างรัน แล้วถอดออก)
2. เล่นซ้ำกับข้อมูลจริง: `python3 -m novel_engine.replay compare --data-root <checkout หลัก>` ต้องได้ 56 ตอน ตรง 56 ต่าง 0 และ `crosscheck` ได้ 31 / 38 / 0 ชุดอ้างอิงและสำเนาสำรองสองชุดไม่เปลี่ยน ยืนยันด้วยค่าแฮชก่อนและหลัง
3. คัดลอกรายงานดิบที่ถอดลงเครื่อง ก่อน merge: ดึง 1,186 ไฟล์จาก commit `9ea2a76` ด้วย `git archive` ที่รันใน worktree นี้ ลง `<checkout หลัก>/07_Reports/archive/sentinel-raw/` ตรวจจำนวนไฟล์และ SHA-256 ของทุกไฟล์กับเนื้อหาใน Git และยืนยันด้วย `git check-ignore` ใน worktree นี้ว่าเส้นทาง `07_Reports/archive/sentinel-raw/` ถูกกันไว้ ไม่รันคำสั่ง Git ใน checkout หลัก และไม่แตะไฟล์อื่นที่นั่น
4. ไม่สร้าง wheel เพราะ `pyproject.toml` ไม่เปลี่ยน ถ้าเปลี่ยน ให้ตรวจแบบเดียวกับ PR #39

ข้อจำกัดของข้อ 2: ตัวเล่นซ้ำอ่าน prompt และการตั้งค่าของเรื่องจาก checkout หลัก ซึ่งยังมีไฟล์ที่ PR นี้ลบ การเทียบ 56 ตอนจึงพิสูจน์ว่าโค้ดแกนให้ผลเท่าเดิม ส่วนข้อที่ว่าไม่มีอะไรอ่านไฟล์ที่ลบ พิสูจน์ด้วยเทสต์โครงสร้างของ Task 1 และ Task 2 ซึ่งรันใน worktree และบน CI ที่ไม่มีไฟล์เหล่านั้น

## สิ่งที่รอเจ้าของ

| เมื่อไร | สิ่งที่ต้องทำหรือตัดสิน |
| --- | --- |
| ก่อนลงมือ | ตรวจตาราง "ข้อตัดสินที่แผนนี้ทำไว้" แล้วอนุมัติแผน |
| ก่อน merge | จัดการงานค้างใน `AGENTS.md` ที่ checkout หลัก: commit หรือทิ้ง ฉบับที่ค้างอยู่เขียนโครงใหม่ทั้งไฟล์และยังอ้าง `novel_pipeline/`, `ARCHITECTURE.md`, `NOVEL_OPERATOR_GUIDE.md` การดึง `main` จะถูก Git ปฏิเสธจนกว่าจะจัดการ ข้อความ PR จะบอกสามจุดที่ต้องแก้ในฉบับนั้นด้วย |
| ก่อน merge | ยอมให้ผู้คุมเขียนสำเนารายงานดิบลง `07_Reports/archive/sentinel-raw/` ใน checkout หลัก (การอนุมัติแผนนี้ถือเป็นการยอม) |
| ตอนอนุมัติ PR | PR แก้ `MoonRead/README.md` การ merge อาจทำให้เว็บ deploy โดยเนื้อหาและหน้าตาไม่เปลี่ยน |
| หลัง merge | ดูส่วนที่จะเปลี่ยนในสกิลนอก repo ก่อนผู้คุมบันทึก ตามเอกสารออกแบบมีจุดเดียว: `novel-setup/SKILL.md` บรรทัด 13 ซึ่งอ้าง `PROJECT_BRAIN.md`, `IMPLEMENT_PLAN.md` และ `ARCHITECTURE.md` |

## ข้อความ PR ต้องมี

- ตารางข้อตัดสินของแผนนี้ และข้อตัดสินที่เกิดระหว่างลงมือ
- รายการคำและขอบเขตที่มีเฉพาะในสำเนาตัวตรวจของ Deep Sea Embers (จาก Task 1) ให้เจ้าของตัดสินว่าจะเพิ่มเป็น `rejected_variants` หรือไม่
- ตัวเลขของ Task 3: 1,344 / 158 / 1,186 และ 376 เป็น 126 พร้อมหลักฐานว่าไฟล์ที่เหลือไม่เปลี่ยน และตำแหน่งสำเนาในเครื่อง
- ตารางว่าเนื้อหาของ playbook ที่ลบไปอยู่ที่ไหน (จาก Task 6)
- รายชื่อ 13 ไฟล์ที่ `init-novel` เลิกสร้างให้เรื่องใหม่ (จาก Task 2)
- บรรทัดของสกิลนอก repo ที่บรรยายพฤติกรรมเดิม (ผลสำรวจ `docs-and-skills.md` ข้อ 5.2) ซึ่งงานนี้ไม่แก้
- ข้อขัดกันที่พบและไม่ได้แก้: `RESEARCH_LOG_FORMAT.md` ให้ push ทันที ขัดกับ `AGENTS.md`; `AGENTS.md` บรรทัด 28 อ้าง ledger ที่ไม่มีอะไรเขียน
- หลัง merge: ดึง `main` ที่ checkout หลัก แล้วรัน `python3 scripts/verify.py`
