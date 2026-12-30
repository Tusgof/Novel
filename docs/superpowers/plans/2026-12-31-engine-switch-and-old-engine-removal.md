# สลับคำสั่งมาที่ `novel_engine` และลบเครื่องเดิม (PR ที่ 2 ส่วนแรก) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** ให้คำสั่ง `novel-pipeline` และตัวเชื่อม provider ใช้ `novel_engine` แล้วลบแพ็กเกจ `novel_pipeline/` กับทุกไฟล์ที่พึ่งมัน โดยไม่เสียเทสต์ของโค้ดที่ยังอยู่

**Architecture:** เก็บค่าที่เทสต์เทียบกับเครื่องเดิมลงไฟล์ก่อน ขณะที่เครื่องเดิมยังรันได้ จากนั้นย้ายเทสต์ของสคริปต์ที่ยังอยู่ออกจากไฟล์ที่ import เครื่องเดิม ปรับตัวเล่นซ้ำให้ทำงานได้โดยไม่มีเครื่องเดิม สลับตัวเชื่อมและคำสั่ง แล้วจึงลบ ทุก Task จบด้วยชุดเทสต์ผ่าน

**Tech Stack:** Python 3.11 ขึ้นไป (CI ใช้ 3.14), PyYAML, `unittest` และ `unittest.mock` จากไลบรารีมาตรฐาน

**Spec:** `docs/superpowers/specs/2026-12-30-engine-rebuild-and-folder-cleanup-design.md` ข้อ 2, 3 และ 6 แผนนี้ครอบคลุมสองรายการแรกของข้อ 6 (สลับคำสั่ง และลบแพ็กเกจ `novel_pipeline/`) ส่วนที่เหลือของข้อ 6 อยู่ในแผนถัดไป ดูหัวข้อ "สิ่งที่แผนนี้ไม่ทำ"

**ผลสำรวจที่แผนนี้อ้าง** (ไฟล์ในเครื่อง ไม่อยู่ใน Git): `.superpowers/sdd/pr2-prep/engine-references.md`, `leftovers-and-reports.md`, `docs-and-skills.md` ตัวเลขและเลขบรรทัดในแผนนี้มาจากไฟล์เหล่านี้ ซึ่งสำรวจที่ commit `1d6f96b`

## Global Constraints

- ระบบปฏิบัติการ: macOS บนเครื่องเจ้าของ และ Linux บน CI เท่านั้น ห้ามเพิ่มโค้ดเฉพาะ Windows
- Dependency: `PyYAML>=6.0` เท่านั้น ห้ามเพิ่ม
- ห้ามเรียก provider และห้ามดึงต้นฉบับจากเว็บ ทุกเทสต์ใช้คำตอบที่เขียนขึ้นเองหรือที่บันทึกไว้
- ห้ามเปลี่ยนโมเดล เส้นทาง provider ข้อความ prompt จำนวนขั้นตอนแปล และพฤติกรรมตัวตรวจ พฤติกรรมของ `novel_engine/` เปลี่ยนได้เฉพาะสี่จุดที่ Task 4 ระบุ
- ห้ามแก้ไฟล์ใน `<เรื่อง>/.system/` อ่านได้อย่างเดียว คำสั่ง shell ที่มีข้อความ `.system` ถูกกฎสิทธิ์ของเจ้าของกันไว้ ห้ามหาทางอ้อม ให้อ่านด้วยเครื่องมืออ่านไฟล์หรือผ่านโค้ดของโปรเจกต์
- ห้ามแก้ `AGENTS.md` ใน PR นี้ เพราะเจ้าของมีงานค้างในไฟล์นี้ที่ checkout หลัก
- ห้ามแก้หรือลบ `scripts/openrouter_provider_shim.py` เพราะ `providers.yaml` ของเจ็ดเรื่องยังอ้างถึง และตัวโหลดการตั้งค่าล้มเมื่อไฟล์หาย
- ไฟล์ใน `scripts/` แก้ได้สองไฟล์เท่านั้น: `opencode_provider_shim.py` (เฉพาะสองบรรทัด import) และ `verify.py` (เฉพาะขั้นที่รันเทสต์ใน `Deep Sea Embers/`)
- ห้ามแตะ `MoonRead/`, `prompts/`, `00_Config/`, `01_Research_Log/`, `07_Reports/` และไฟล์ใต้ `07_Reports/` ของทุกเรื่อง ตัวตรวจ `scripts/verify.py` ผูกค่าแฮชกับไฟล์เก่า 376 ไฟล์ในโฟลเดอร์เหล่านี้
- ไฟล์ที่ Git ติดตามห้ามมีเส้นทางเฉพาะเครื่อง (`/Users/…`, `/home/…`, ชื่อไดรฟ์) รวมถึงไฟล์ค่าที่เก็บไว้ใน Task 1
- ชื่อที่ห้ามเปลี่ยน: ชื่อคำสั่ง `novel-pipeline`, โฟลเดอร์ `scripts/`, ตัวแปร `NOVEL_PIPELINE_TRACE_DIR`, `NOVEL_PIPELINE_TRACE_CONTEXT`, `NOVEL_PIPELINE_PROVIDER_USAGE_FILE`
- เทสต์เลิกได้เฉพาะเทสต์ของโค้ดที่ถูกลบใน PR นี้ เทสต์ของโค้ดที่ยังอยู่ต้องย้ายหรือคงค่าไว้ เทสต์ที่ถูกเลิกทุกข้อต้องมีชื่อและเหตุผลในรายงานของ Task
- ทำงานใน worktree ของ branch `refactor/engine-switch` ห้าม push ห้ามเปิด PR ผู้ลงมือ commit ได้ และทุก commit ลงท้ายด้วยบรรทัด `Co-Authored-By` ของโมเดลที่เขียน
- คำสั่งตรวจของทุก Task (รันที่ระดับบนสุดของ worktree ทั้งสามคำสั่งต้องผ่าน):
  - `python3 -m unittest discover -b`
  - `python3 -m unittest discover -s scripts`
  - `python3 scripts/workspace_health.py check`

## Review Focus

1. ตัวเชื่อม `scripts/opencode_provider_shim.py` ถูกเรียกในเครื่องที่ import `novel_pipeline` ไม่ได้ ต้องเริ่มทำงานได้ถึงการอ่านอาร์กิวเมนต์ของตัวเอง ไม่ล้มด้วย `ModuleNotFoundError` (เทสต์ใน Task 4)
2. เรื่องที่ `providers.yaml` อ้าง `scripts/openrouter_provider_shim.py` โดยไม่มีขั้นตอนใดใช้ ต้องโหลดการตั้งค่าได้หลังลบ ทั้งเก้าเรื่องในทะเบียน ไม่ใช่หกเรื่อง (เทสต์ใน Task 5)
3. คำสั่ง `build-reference` ถูกชี้ไปที่ชุดอ้างอิงที่เครื่องเดิมสร้างไว้ ต้องปฏิเสธก่อนเขียนหรือลบไฟล์ใด เพราะชุดนั้นสร้างใหม่ไม่ได้อีก (เทสต์ใน Task 3)
4. ไฟล์ Python ที่ Git ติดตามยัง import `novel_pipeline` หลังลบ เช่นสคริปต์ในโฟลเดอร์นิยาย ต้องถูกจับได้ด้วยเทสต์ ไม่ใช่พบตอนรัน (เทสต์ใน Task 5)
5. ผู้ใช้พิมพ์ `python3 -m novel_engine.cli …` ซึ่งเป็นรูปที่ได้จากการแทนชื่อแพ็กเกจในคำสั่งเดิม ต้องรันคำสั่งจริง ไม่จบเงียบด้วยรหัส 0 (เทสต์ใน Task 4)

---

## ข้อตัดสินที่แผนนี้ทำไว้

| เรื่อง | ข้อตัดสิน | เหตุผล |
| --- | --- | --- |
| ขนาดของ PR | แบ่งข้อ 6 ของเอกสารออกแบบเป็นสอง PR แผนนี้คือใบแรก | ใบแรกแตะโค้ดและเทสต์ ใบที่สองแตะของตกค้าง รายงาน และคู่มือ ตรวจแยกกันได้ และใบแรกไม่ต้องรอเจ้าของจัดการงานค้างใน `AGENTS.md` |
| `scripts/openrouter_provider_shim.py` | คงไว้ | เอกสารออกแบบให้ลบ "หลังยืนยันว่าไม่มี `providers.yaml` ของเรื่องใดอ้างถึง" ผลสำรวจพบเจ็ดเรื่องอ้าง และ `.system/` ห้ามแก้ก่อนส่วนที่ 4 |
| เทสต์ที่เทียบเครื่องเดิมกับแกนใหม่ | เปลี่ยนเป็นเทสต์ที่เทียบแกนใหม่กับค่าที่เก็บจากเครื่องเดิม | เทสต์เหล่านี้ตรวจโค้ดของแกนใหม่ซึ่งยังอยู่ จึงเลิกไม่ได้ |
| เทสต์ใน `Deep Sea Embers/test_translation.py` | ย้ายเฉพาะเทสต์ของสคริปต์และข้อมูลที่ยังอยู่ ที่เหลือเลิกพร้อมเครื่องเดิม | แผนของ PR ที่ 1 ตัดสินไว้แล้วว่าเทสต์ของเครื่องเดิมข้อใดย้าย (บรรทัด 503, 621, 763, 1047 ของแผนนั้น) |
| ตัวเล่นซ้ำ | คงคำสั่งทั้งสามไว้ `build-reference` ใช้แกนใหม่ และปฏิเสธชุดที่เครื่องอื่นสร้าง | ชุดอ้างอิงเดิมยังใช้เทียบได้ต่อใน PR ถัดไป และรอบรันใหม่ของแกนใหม่เพิ่มเป็นชุดอ้างอิงได้ |
| สคริปต์ใน `Deep Sea Embers/scripts/` | ลบเฉพาะไฟล์ที่ import เครื่องเดิม | ไฟล์ที่เหลือรวมสำเนาตัวเชื่อม ถูกลบในแผนถัดไปพร้อมสคริปต์ของเรื่องอื่น |

## สิ่งที่แผนนี้ไม่ทำ

อยู่ในแผนถัดไป (PR ที่ 2 ส่วนหลัง): ของตกค้างที่เหลือใน Deep Sea Embers (`reader-web/`, `skills/`, playbook, สคริปต์ที่เหลือ), สคริปต์ในโฟลเดอร์ของเรื่องอื่น, สำเนา `00_Templates/`, prompt รายเรื่องที่ไม่มีอะไรอ่าน, `scripts/verify_experiment_source_parity.py`, การถอดรายงาน Sentinel ดิบออกจาก Git, การเขียนคู่มือและเอกสารสถาปัตยกรรมใหม่, การแก้ `AGENTS.md`, สกิลนอก repo, ข้อความ `--help` ของตัวเลือกที่ถูกปฏิเสธ

## โครงไฟล์

| ไฟล์ | การเปลี่ยน | Task |
| --- | --- | --- |
| `tests/golden/old_engine_values.json` | ใหม่: ค่าที่เก็บจากเครื่องเดิม | 1 |
| `tests/golden/capture_from_old_engine.py` | ใหม่ใน Task 1 แล้วลบใน Task 5 (เหลือในประวัติ Git เป็นหลักฐานที่มาของค่า) | 1, 5 |
| `tests/test_engine_pinned_values.py` | เปลี่ยนชื่อจาก `tests/test_engine_equivalence.py` | 1 |
| `tests/test_engine_{adapters,cli,config,providers,run,setup,title_tool}.py`, `tests/test_replay_chapter.py` | เทสต์ที่เทียบเครื่องเดิมเปลี่ยนเป็นเทียบค่าที่เก็บไว้ | 1 |
| `tests/test_opencode_shim.py`, `tests/test_openrouter_shim.py`, `tests/test_sentinel.py`, `tests/test_output_guardrails.py`, `tests/test_workspace_health.py`, `tests/test_workspace_data.py`, `tests/test_verify.py` | ใหม่: เทสต์ที่ย้ายจากระดับบนสุดและจาก Deep Sea Embers | 2 |
| `test_*.py` ที่ระดับบนสุด 10 ไฟล์, `Deep Sea Embers/test_translation.py`, `Deep Sea Embers/test_fanfiction_jina_adapter.py` | ลบ | 2 |
| `scripts/verify.py` | ตัดสองขั้นที่รันเทสต์ใน Deep Sea Embers | 2 |
| `novel_engine/replay/{engines,reference,compare,__main__}.py`, `tests/test_replay_*.py`, `tests/replay_fixture.py` | ตัวเล่นซ้ำไม่โหลดเครื่องเดิม | 3 |
| `scripts/opencode_provider_shim.py`, `pyproject.toml`, `novel_engine/cli.py`, `novel_engine/titles.py`, `novel_engine/title_tool.py` | สลับ | 4 |
| `novel_pipeline/`, `Deep Sea Embers/novel_pipeline/`, `Deep Sea Embers/pyproject.toml`, สคริปต์ 8 ไฟล์ในโฟลเดอร์นิยาย | ลบ | 5 |
| `novel_engine/types.py`, `novel_engine/config.py`, `tests/test_engine_layout.py` | ลบชื่อแฝงที่ไม่ใช้ และเพิ่มเทสต์กันการ import เครื่องเดิม | 5 |
| `ARCHITECTURE.md`, `NOVEL_OPERATOR_GUIDE.md`, `README.md`, `.agents/skills/novel-verify/references/features/*.md` | แก้เฉพาะข้อความที่เป็นเท็จหลังลบ | 6 |

---

### Task 1: เก็บค่าจากเครื่องเดิมลงไฟล์ และเลิกเทียบสด

**Files:**
- Create: `tests/golden/old_engine_values.json`, `tests/golden/capture_from_old_engine.py`
- Rename: `tests/test_engine_equivalence.py` → `tests/test_engine_pinned_values.py`
- Modify: `tests/test_engine_adapters.py`, `tests/test_engine_cli.py`, `tests/test_engine_config.py`, `tests/test_engine_providers.py`, `tests/test_engine_run.py`, `tests/test_engine_setup.py`, `tests/test_engine_title_tool.py`, `tests/test_replay_chapter.py` (เฉพาะคลาส `NewEngineReplayTests`), `tests/support.py`

**Interfaces:**
- Produces: `tests.support.pinned(test_id: str) -> dict` คืนค่าที่เก็บไว้ของเทสต์หนึ่งข้อ โดย `test_id` คือ `"<ชื่อไฟล์เทสต์ไม่มี .py>::<ชื่อเทสต์>"` และยก `KeyError` เมื่อไม่มี
- Produces: ไฟล์ `tests/golden/old_engine_values.json` รูป `{"<test_id>": {"<case key>": <value>}}` เรียงคีย์ เข้ารหัส UTF-8 ไม่ escape อักษรไทย

เทสต์ที่ต้องเปลี่ยนมี 39 ข้อ: `test_engine_equivalence.py` 17, `test_engine_cli.py` 8, `test_engine_run.py` 5, `test_engine_adapters.py` 2, `test_engine_providers.py` 2, `test_engine_title_tool.py` 2, `test_engine_config.py` 1, `test_engine_setup.py` 1, `test_replay_chapter.py` 1 รายชื่อและสิ่งที่แต่ละข้อยังไม่ได้ตรึงค่าอยู่ในผลสำรวจ `engine-references.md` ข้อ 2.1 และ 2.2

กติกาการเก็บค่า:

- ค่าที่เก็บคือผลของ**เครื่องเดิม** ต่อกรณีเดียวกับที่เทสต์ปัจจุบันป้อน ห้ามเก็บจากแกนใหม่
- เก็บค่าเต็ม ถ้าค่าเดียวยาวเกิน 2,000 อักขระให้เก็บ `{"sha256": "<hex>", "length": <n>}` ของข้อความ UTF-8 แทน
- เส้นทางของโฟลเดอร์ชั่วคราวในค่าใดก็ตาม ให้แทนด้วย `<ROOT>` ก่อนเก็บและก่อนเทียบ
- ค่าที่ขึ้นกับตำแหน่งสัมบูรณ์ของไฟล์ หรือกับเนื้อหาไฟล์ตั้งค่าของเรื่องที่ลงทะเบียน (เช่นค่าแฮชของ checkpoint ที่รวมเส้นทางคลังศัพท์ และผลโหลดการตั้งค่าทั้งเก้าเรื่อง) ไม่เก็บ ให้เทสต์ข้อนั้นตรวจคุณสมบัติที่ไม่ขึ้นกับเครื่องแทน (ข้อมูลเข้าเดิมให้ค่าเดิม ข้อมูลเข้าต่างให้ค่าต่าง) และระบุในรายงานว่าข้อใดใช้วิธีนี้
- `test_new_and_old_loaders_agree_for_every_registered_novel` ใน `test_engine_config.py` ไม่เก็บค่า ให้เหลือเป็นเทสต์ว่าการตั้งค่าของทุกเรื่องในทะเบียนโหลดได้ด้วยแกนใหม่

- [ ] **Step 1: เขียน `tests/golden/capture_from_old_engine.py`**

สคริปต์รันด้วย `python3 tests/golden/capture_from_old_engine.py` จากระดับบนสุด เรียกเครื่องเดิมด้วยกรณีเดียวกับเทสต์ทั้ง 39 ข้อ แล้วเขียน `tests/golden/old_engine_values.json` ตามกติกาข้างบน รันสองครั้งต้องได้ไฟล์เหมือนกันทุกไบต์

- [ ] **Step 2: รันสคริปต์ และตรวจไฟล์ที่ได้**

Run: `python3 tests/golden/capture_from_old_engine.py && python3 tests/golden/capture_from_old_engine.py && git status --short tests/golden`
Expected: มีไฟล์ JSON หนึ่งไฟล์ การรันครั้งที่สองไม่เปลี่ยนไฟล์ และ `grep -c '/Users/\|/home/\|/private/\|/var/folders' tests/golden/old_engine_values.json` ได้ 0

- [ ] **Step 3: เพิ่ม `pinned(test_id)` ใน `tests/support.py` พร้อมเทสต์**

```python
class PinnedValuesTests(unittest.TestCase):
    def test_unknown_test_id_is_an_error(self):
        with self.assertRaises(KeyError):
            pinned("test_engine_pinned_values::no_such_test")

    def test_every_stored_test_id_names_an_existing_test(self):
        # อ่านทุกคีย์ในไฟล์ แล้วตรวจว่าไฟล์เทสต์และชื่อเทสต์นั้นมีจริง
        ...
```

เทสต์สองข้อนี้อยู่ใน `tests/test_engine_pinned_values.py`

- [ ] **Step 4: เปลี่ยนเทสต์ทั้ง 39 ข้อให้เทียบผลของแกนใหม่กับ `pinned(...)`**

แต่ละข้อคงกรณีทดสอบและข้อยืนยันเดิมที่เป็นค่าตายตัวไว้ทุกข้อ และแทนครึ่งที่เรียกเครื่องเดิมด้วยค่าที่เก็บไว้ ลบ import ของ `novel_pipeline` และการเรียก `load_engine("novel_pipeline")` ออกจากไฟล์เทสต์เจ็ดไฟล์ของ `test_engine_*` และจากคลาส `NewEngineReplayTests` `tests/test_engine_title_tool.py` ต้องไม่โหลด `Deep Sea Embers/scripts/translate_chapter_titles.py` อีก

- [ ] **Step 5: รันชุดเทสต์**

Run: คำสั่งตรวจสามคำสั่งใน Global Constraints
Expected: ผ่านทั้งหมด จำนวนเทสต์ใน `tests/` ไม่น้อยกว่าก่อนเริ่ม (291) บวกสอง

- [ ] **Step 6: พิสูจน์ว่าเทสต์จับความต่างได้**

แก้ค่าในไฟล์ JSON หนึ่งค่าต่อไฟล์เทสต์ที่แก้ (เก้าไฟล์ เก้าค่า) รันเทสต์ไฟล์นั้น ต้องล้มที่ข้อที่แก้ แล้วคืนค่าเดิมด้วย `git checkout -- tests/golden/old_engine_values.json` บันทึกผลทั้งเก้าครั้งในรายงาน

- [ ] **Step 7: ตรวจว่าไฟล์เทสต์เจ็ดไฟล์ไม่อ้างเครื่องเดิม**

Run: `git grep -n "novel_pipeline" -- tests/test_engine_adapters.py tests/test_engine_cli.py tests/test_engine_config.py tests/test_engine_providers.py tests/test_engine_run.py tests/test_engine_setup.py tests/test_engine_title_tool.py tests/test_engine_pinned_values.py`
Expected: ไม่มีบรรทัดใดเป็น `import` หรือการเรียก `load_engine` (ข้อความในสตริงที่เป็นชื่อเครื่องในค่าที่เก็บไว้ยอมได้ และต้องระบุในรายงาน)

- [ ] **Step 8: Commit**

```bash
git add tests
git commit -m "Pin the old engine's values so the comparison tests no longer need it"
```

### Task 2: ย้ายเทสต์ของสคริปต์ที่ยังอยู่ และเลิกเทสต์ของเครื่องเดิม

**Files:**
- Create: `tests/test_opencode_shim.py`, `tests/test_openrouter_shim.py`, `tests/test_sentinel.py`, `tests/test_output_guardrails.py`, `tests/test_workspace_health.py`, `tests/test_workspace_data.py`, `tests/test_verify.py`
- Modify: `tests/test_engine_title_tool.py`, `tests/test_engine_adapters.py` หรือไฟล์ `tests/test_engine_*` อื่น เมื่อพบเทสต์ที่ไม่มีคู่, `scripts/verify.py`
- Delete: `test_lean_formatting.py`, `test_opencode_provider.py`, `test_semantic_detection.py`, `test_source_state_readiness.py`, `test_toonnovel_adapter.py`, `test_verify.py`, `test_wetriedtls_adapter.py`, `test_workspace_health.py`, `test_workspace_routing.py`, `test_xszj_adapter.py`, `Deep Sea Embers/test_translation.py`, `Deep Sea Embers/test_fanfiction_jina_adapter.py`

**Interfaces:**
- Consumes: ไม่มี
- Produces: ไม่มีไฟล์เทสต์เหลือที่ระดับบนสุดและใน `Deep Sea Embers/` เทสต์ทั้งหมดของ Python อยู่ใน `tests/` และ `scripts/`

ตารางปลายทาง (จำนวนตามผลสำรวจ `engine-references.md` ข้อ 2.4 และ 2.5 และ `leftovers-and-reports.md` ข้อ 2.4 ซึ่งมีรายชื่อเทสต์ทุกข้อ):

| ที่มา | จำนวน | ปลายทาง |
| --- | --- | --- |
| `test_opencode_provider.py` เทสต์ของตัวเชื่อม | 6 | `tests/test_opencode_shim.py` |
| `test_opencode_provider.py` เทสต์ของเครื่องเดิม | 3 | เลิก หลังยืนยันคู่ใน `tests/` |
| `test_semantic_detection.py` เทสต์ของ Sentinel | 14 | `tests/test_sentinel.py` |
| `test_semantic_detection.py` เทสต์ของเครื่องเดิม | 1 | เลิก หลังยืนยันคู่ |
| `test_workspace_health.py` | 16 | `tests/test_workspace_health.py` ใช้ `novel_engine.config.load_app_config` |
| `test_workspace_health.py` เทสต์รายงาน recovery-drill | 1 | เลิก (โค้ดถูกลบ) |
| `test_verify.py` | 3 | `tests/test_verify.py` ไม่เปลี่ยนเนื้อหา |
| `test_lean_formatting.py` 4, `test_source_state_readiness.py` 6, `test_toonnovel_adapter.py` 9, `test_wetriedtls_adapter.py` 9, `test_xszj_adapter.py` 6, `test_workspace_routing.py` 22 | 56 | เลิก หลังยืนยันคู่ทีละข้อ |
| `Deep Sea Embers/test_fanfiction_jina_adapter.py` | 3 | เลิก หลังยืนยันคู่ใน `tests/test_engine_adapters.py` |
| `Deep Sea Embers/test_translation.py` เทสต์ตัวตรวจผลแปล | 16 | `tests/test_output_guardrails.py` ตรวจ `scripts/check_output_quality_guardrails.py` ที่ระดับบนสุด |
| `Deep Sea Embers/test_translation.py` เทสต์ Sentinel | 5 | `tests/test_sentinel.py` ตรวจ `scripts/sentinel_quality_report.py` โดยตรง |
| `Deep Sea Embers/test_translation.py` เทสต์ตัวเชื่อม OpenRouter | 5 | `tests/test_openrouter_shim.py` ตรวจ `scripts/openrouter_provider_shim.py` ที่ระดับบนสุด |
| `Deep Sea Embers/test_translation.py` เทสต์ข้อมูลที่ Git ติดตาม (ทะเบียน โน้ตคลังศัพท์ของ Horror Game Developers และ Re Zero) | 4 | `tests/test_workspace_data.py` |
| `Deep Sea Embers/test_translation.py`: `test_title_glossary_requirements_prefer_longest_overlapping_source_term`, `test_title_provider_uses_configured_fallback_after_primary_failure` | 2 | `tests/test_engine_title_tool.py` ตรวจ `novel_engine.title_tool` |
| `Deep Sea Embers/test_translation.py` ที่เหลือ | 201 | เลิกพร้อมเครื่องเดิม และพร้อมสคริปต์ที่ Task 5 ลบ |

กติกา:

- "ยืนยันคู่" คือ เปิดเทสต์ที่จะเลิกและเทสต์คู่ใน `tests/` อ่านข้อยืนยันทั้งสองฝั่ง เทสต์คู่ต้องยืนยันสิ่งเดียวกันหรือมากกว่ากับโค้ดของ `novel_engine` ถ้าไม่มีคู่ หรือคู่ยืนยันน้อยกว่า ให้ย้ายเทสต์นั้นเข้าไฟล์ `tests/test_engine_*` ที่ตรงเรื่อง โดยเปลี่ยน import ตามตารางชื่อโมดูลในผลสำรวจ `engine-references.md` ข้อ 1.9 รายงานต้องมีตารางของเทสต์ที่เลิกทุกข้อ (63 ข้อจากระดับบนสุดและไฟล์ adapter ของ Deep Sea Embers) พร้อมชื่อไฟล์และชื่อเทสต์คู่
- เทสต์ที่ย้ายจาก `test_translation.py` เป็นฟังก์ชันที่ใช้ `assert` ให้เขียนเป็นเมธอดของ `unittest.TestCase` โดยคงข้อยืนยันเดิมทุกข้อ
- เทสต์ที่ย้ายแล้วไม่ผ่านกับโค้ดที่ยังอยู่: ห้ามแก้โค้ดที่ถูกทดสอบ ให้รายงานชื่อเทสต์ ข้อความที่ล้ม และสาเหตุ เลิกได้เมื่อพฤติกรรมที่เทสต์ตรึงมีเฉพาะในสำเนาของ Deep Sea Embers ที่จะถูกลบ ถ้าเทสต์ชี้ว่าสคริปต์ที่ระดับบนสุดขาดการตรวจที่สำเนามี ให้เขียนเป็นข้อค้นพบสำหรับเจ้าของในรายงาน ไม่แก้ในงานนี้
- ใน `test_translation.py` มี 47 ข้อที่ไม่เคยถูกเรียก ข้อที่อยู่ในกลุ่มที่ต้องย้ายให้ย้ายด้วย ถ้าไม่ผ่านให้ทำตามข้อก่อนหน้า

- [ ] **Step 1: ย้ายเทสต์ตามตาราง ทีละไฟล์ปลายทาง แล้วรันไฟล์นั้น**

Run (ตัวอย่างหนึ่งไฟล์): `python3 -m unittest tests.test_sentinel -v`
Expected: จำนวนเทสต์เท่ากับที่ย้าย (19 สำหรับ `tests/test_sentinel.py`) ลบด้วยข้อที่รายงานว่าเลิก

- [ ] **Step 2: ยืนยันคู่ของเทสต์ที่จะเลิก และย้ายข้อที่ไม่มีคู่**

- [ ] **Step 3: ลบไฟล์เทสต์ 12 ไฟล์ในรายการ Delete**

- [ ] **Step 4: ตัดสองขั้นออกจาก `scripts/verify.py`**

ลบบรรทัดที่ตั้งตัวแปร `dse` และสองบรรทัด `subprocess.run` ที่ใช้ `cwd=dse` ห้ามแก้ส่วนอื่นของไฟล์

- [ ] **Step 5: รันชุดเทสต์ และตรวจว่าไม่มีไฟล์เทสต์ค้าง**

Run: คำสั่งตรวจสามคำสั่ง และ `git ls-files 'test_*.py' 'Deep Sea Embers/test_*.py'`
Expected: เทสต์ผ่านทั้งหมด คำสั่ง `git ls-files` ไม่พิมพ์อะไร

- [ ] **Step 6: Commit**

```bash
git add -A tests scripts/verify.py 'test_*.py' 'Deep Sea Embers/test_translation.py' 'Deep Sea Embers/test_fanfiction_jina_adapter.py'
git commit -m "Move the tests of surviving scripts into tests/ and retire the old engine's tests"
```

### Task 3: ตัวเล่นซ้ำที่ไม่ต้องมีเครื่องเดิม

**Files:**
- Modify: `novel_engine/replay/engines.py`, `novel_engine/replay/reference.py`, `novel_engine/replay/compare.py`, `novel_engine/replay/__main__.py`, `tests/replay_fixture.py`, `tests/test_replay_chapter.py`, `tests/test_replay_compare.py`, `tests/test_replay_fake_provider.py`, `tests/test_replay_output_path.py`, `tests/test_replay_reference.py`

**Interfaces:**
- Produces: `load_engine(name: str) -> EngineHandle` รับ `"novel_engine"` เท่านั้น ชื่อ `"novel_pipeline"` ยก `ValueError` ด้วยข้อความ `The old engine novel_pipeline was removed; entries it built can still be compared, not rebuilt.` ชื่ออื่นยก `ValueError("Unknown engine: <name>")` ตามเดิม
- Produces: `build_reference(..., engine_name: str = "novel_engine")`
- Produces: `class ForeignReferenceError(ValueError)` ใน `novel_engine/replay/reference.py`
- Produces: `tests.replay_fixture.mark_built_by(reference_dir: Path, engine_name: str) -> None` เขียนชื่อเครื่องที่สร้างลงทุกรายการของชุดอ้างอิงในเทสต์ เพื่อจำลองชุดที่เครื่องอื่นสร้าง

พฤติกรรมใหม่:

- `build_reference` ตรวจชุดอ้างอิงปลายทางก่อนเขียนหรือลบไฟล์ใด ถ้ามีรายการที่อ่านได้อย่างน้อยหนึ่งรายการซึ่งช่อง `engine` ไม่ใช่เครื่องที่กำลังสร้าง ให้ยก `ForeignReferenceError` ข้อความระบุชื่อเครื่องที่พบและบอกให้ใช้ `--out` อื่น คำสั่ง `build-reference` แปลงเป็นรหัสออก 2 ทาง stderr โดยไม่มี traceback การตรวจนี้ใช้กับทั้งกรณีมีและไม่มี `--replace`
- `compare` ไม่มีตัวเลือก `--engine` แล้ว ใช้ `novel_engine` เสมอ ตัวเลือก `--allow-same-engine` คงเดิม

- [ ] **Step 1: เขียนเทสต์ที่ล้ม**

```python
# tests/test_replay_reference.py
def test_refuses_a_reference_set_built_by_another_engine(self):
    build_reference(**self.args)                      # สร้างด้วย novel_engine
    before = tree_digest(self.out_root / "reference")
    mark_built_by(self.out_root / "reference", "novel_pipeline")
    marked = tree_digest(self.out_root / "reference")
    for replace in (False, True):
        with self.assertRaises(ForeignReferenceError) as caught:
            build_reference(**self.args, replace=replace)
        self.assertIn("novel_pipeline", str(caught.exception))
        self.assertIn("--out", str(caught.exception))
        self.assertEqual(tree_digest(self.out_root / "reference"), marked)
    self.assertNotEqual(before, marked)

def test_command_reports_a_foreign_reference_without_a_traceback(self):
    # รัน main(["build-reference", ...]) กับชุดที่ mark_built_by แล้ว
    # รหัสออก 2, stderr มี "novel_pipeline" และไม่มี "Traceback"
    ...

# tests/test_replay_chapter.py
def test_the_removed_engine_is_named_in_the_error(self):
    with self.assertRaisesRegex(ValueError, "novel_pipeline was removed"):
        load_engine("novel_pipeline")

# tests/test_replay_compare.py
def test_compare_has_no_engine_option(self):
    # main(["compare", "--data-root", ..., "--engine", "novel_engine"]) จบด้วย SystemExit(2)
    ...

def test_a_set_built_by_the_removed_engine_is_compared(self):
    # สร้างด้วย novel_engine, mark_built_by(..., "novel_pipeline"), compare ไม่ต้องใช้
    # allow_same_engine, summary["reference_engines"] == ["novel_pipeline"], ไม่มี mismatch
    ...
```

ชื่ออาร์กิวเมนต์และตัวช่วยให้ใช้ของที่ไฟล์เทสต์มีอยู่ (`tests/support.py` มี `tree_digest`)

- [ ] **Step 2: รันให้เห็นว่าล้ม**

Run: `python3 -m unittest tests.test_replay_reference tests.test_replay_chapter tests.test_replay_compare`
Expected: ห้าข้อใหม่ล้ม เพราะยังไม่มี `ForeignReferenceError`, `mark_built_by` และข้อความใหม่

- [ ] **Step 3: แก้โค้ดตัวเล่นซ้ำตาม Interfaces และพฤติกรรมใหม่**

- [ ] **Step 4: เปลี่ยนเทสต์เดิมของตัวเล่นซ้ำให้สร้างข้อมูลด้วยแกนใหม่**

`setUp` และ fixture ทุกตัวสร้างรอบรันและชุดอ้างอิงด้วย `load_engine("novel_engine")` เทสต์ที่ต้องการชุดซึ่งเครื่องอื่นสร้าง (ตัวกันการเทียบกับตัวเอง บรรทัด `reference engines:` และสตริง `novel_pipeline` ที่บรรทัด 361-379 และ 458 ของ `tests/test_replay_compare.py`) ใช้ `mark_built_by` เทสต์ที่ patch `lean._run_production_sentinel` (`tests/test_replay_chapter.py:116`) เปลี่ยนเป็น `novel_engine.run.gate.run_production_sentinel` import สองชื่อใน `tests/test_replay_fake_provider.py` เปลี่ยนเป็นของ `novel_engine` ข้อยืนยันเดิมทุกข้อต้องคงอยู่ ข้อที่คงไม่ได้ให้ระบุในรายงานพร้อมเหตุผล

- [ ] **Step 5: รันชุดเทสต์**

Run: คำสั่งตรวจสามคำสั่ง และ `git grep -n "novel_pipeline" -- novel_engine tests`
Expected: เทสต์ผ่านทั้งหมด จำนวนเทสต์ของตัวเล่นซ้ำไม่น้อยกว่า 123 บวกห้า ลบด้วยข้อที่รายงาน ผล `git grep` เหลือเฉพาะสตริงชื่อเครื่อง ข้อความของ `load_engine` รายการคำต้องห้ามใน `tests/test_engine_layout.py` ค่า `prog="novel-pipeline"` ไฟล์ค่าที่เก็บไว้ และ `tests/golden/capture_from_old_engine.py`

- [ ] **Step 6: Commit**

```bash
git add novel_engine/replay tests
git commit -m "Let the replay tool work without the old engine"
```

### Task 4: สลับตัวเชื่อม provider และคำสั่ง

**Files:**
- Modify: `scripts/opencode_provider_shim.py:22-23`, `pyproject.toml:9`, `novel_engine/cli.py`, `novel_engine/titles.py:62,72`, `novel_engine/title_tool.py`, `tests/golden/old_engine_values.json` (เฉพาะประโยคในข้อ 3)
- Test: `tests/test_opencode_shim.py`, `tests/test_engine_cli.py`, `tests/test_engine_title_tool.py`, `tests/test_engine_pinned_values.py`

**Interfaces:**
- Consumes: `novel_engine.providers.base._run_provider_process(command, cwd, env, stdin_input, timeout) -> tuple[int, str, str]`, `novel_engine.providers.trace.redact_secrets(text) -> str` (มีอยู่แล้ว ลายเซ็นเท่าของเครื่องเดิม)
- Produces: คำสั่ง `novel-pipeline` ชี้ที่ `novel_engine.cli:main`

สี่จุดที่พฤติกรรมของ `novel_engine/` เปลี่ยน:

1. `python3 -m novel_engine.cli <args>` ทำงานเหมือน `python3 -m novel_engine <args>`
2. ตัวเชื่อม `scripts/opencode_provider_shim.py` import สองฟังก์ชันจาก `novel_engine`
3. ข้อความผิดพลาดสองจุดใน `novel_engine/titles.py` เปลี่ยนประโยค `Run scripts/translate_chapter_titles.py for this range before final assembly.` เป็น `Run the translate-titles command for this range before final assembly.` ส่วนต้นของข้อความคงเดิม
4. `translate-titles` สร้างโฟลเดอร์ `06_Logs` ของเรื่องเมื่อยังไม่มี ก่อนเขียน `title_translation_last.json`

- [ ] **Step 1: เขียนเทสต์ที่ล้ม**

```python
# tests/test_opencode_shim.py
def test_shim_loads_when_the_old_engine_cannot_be_imported(self):
    code = (
        "import sys, runpy; sys.modules['novel_pipeline'] = None; "
        f"runpy.run_path({str(SHIM)!r}, run_name='shim_under_test')"
    )
    result = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, cwd=ROOT)
    self.assertEqual(result.returncode, 0, result.stderr)

# tests/test_engine_cli.py
def test_module_form_of_cli_runs_the_command(self):
    result = subprocess.run(
        [sys.executable, "-m", "novel_engine.cli", "--help"], capture_output=True, text=True, cwd=ROOT)
    self.assertEqual(result.returncode, 0)
    self.assertIn("usage: novel-pipeline", result.stdout)

def test_installed_command_points_at_the_new_engine(self):
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    self.assertEqual(project["project"]["scripts"], {"novel-pipeline": "novel_engine.cli:main"})

# tests/test_engine_pinned_values.py (ในเทสต์ชื่อตอนที่มีอยู่ หรือข้อใหม่)
def test_missing_title_errors_name_a_command_that_exists(self):
    # ทั้งสองกรณีที่ titles.py ยก RuntimeError เรื่องไฟล์ชื่อตอน
    self.assertIn("Run the translate-titles command for this range", message)
    self.assertNotIn("translate_chapter_titles.py", message)

# tests/test_engine_title_tool.py
def test_report_is_written_when_the_logs_folder_does_not_exist(self):
    # เรื่องในเทสต์ไม่มี 06_Logs, รัน translate-titles ด้วย provider ที่เขียนขึ้นเอง
    # คำสั่งจบด้วย 0 และมีไฟล์ 06_Logs/title_translation_last.json
    ...
```

- [ ] **Step 2: รันให้เห็นว่าล้ม**

Run: `python3 -m unittest tests.test_opencode_shim tests.test_engine_cli tests.test_engine_title_tool tests.test_engine_pinned_values`
Expected: ห้าข้อใหม่ล้ม ข้อแรกด้วย `ModuleNotFoundError` หรือ `ImportError` ของ `novel_pipeline`

- [ ] **Step 3: แก้สี่จุด และ `pyproject.toml:9`**

`novel_engine/cli.py` เพิ่มท้ายไฟล์:

```python
if __name__ == "__main__":
    raise SystemExit(main())
```

ใน `tests/golden/old_engine_values.json` แก้เฉพาะประโยคในข้อ 3 ของค่าที่เป็นข้อความผิดพลาดเรื่องไฟล์ชื่อตอน ห้ามแก้ค่าอื่น รายงานต้องแสดง `git diff --stat` ของไฟล์นี้และจำนวนค่าที่แก้ บรรทัด `include` ของ `pyproject.toml` ยังไม่แก้ใน Task นี้

- [ ] **Step 4: รันชุดเทสต์**

Run: คำสั่งตรวจสามคำสั่ง
Expected: ผ่านทั้งหมด

- [ ] **Step 5: Commit**

```bash
git add scripts/opencode_provider_shim.py pyproject.toml novel_engine tests
git commit -m "Point the provider helper and the novel-pipeline command at novel_engine"
```

### Task 5: ลบเครื่องเดิม

**Files:**
- Delete: `novel_pipeline/` (40 ไฟล์), `Deep Sea Embers/novel_pipeline/__init__.py`, `Deep Sea Embers/pyproject.toml`, `tests/golden/capture_from_old_engine.py`
- Delete: `Deep Sea Embers/scripts/translate_chapter_titles.py`, `run_lean_pipeline_experiment.py`, `openrouter_bounded_block_probe.py`, `dry_run_hgd_layout_projection.py`, `project_hgd_ai_layout_sample.py`, `qa_provider_benchmark.py`, `sample_hgd_ai_format_repair.py` (ทั้งเจ็ดอยู่ใน `Deep Sea Embers/scripts/`), `Infinite Regressor Stories/scripts/irs_v6_32_experiment.py`
- Modify: `pyproject.toml:17`, `novel_engine/types.py` (ลบ `AppPaths`), `novel_engine/config.py` (ลบ `load_workspace_config`), `tests/test_engine_layout.py`, `tests/test_engine_config.py`

**Interfaces:**
- Consumes: งานของ Task 1 ถึง 4 (ไม่มีเทสต์ ตัวเล่นซ้ำ หรือตัวเชื่อมใดต้องใช้เครื่องเดิมแล้ว)
- Produces: ไม่มีแพ็กเกจ `novel_pipeline` ใน repo

- [ ] **Step 1: เขียนเทสต์ที่ล้ม**

```python
# tests/test_engine_layout.py
def test_no_tracked_python_file_imports_the_old_engine(self):
    listed = subprocess.run(
        ["git", "ls-files", "-z", "*.py"], cwd=ROOT, capture_output=True, check=True).stdout
    pattern = re.compile(r"^\s*(from|import)\s+novel_pipeline\b", re.MULTILINE)
    offenders = [
        name for name in listed.decode("utf-8").split("\0")
        if name and (ROOT / name).is_file() and pattern.search((ROOT / name).read_text(encoding="utf-8"))
    ]
    self.assertEqual(offenders, [])

def test_the_old_package_is_gone(self):
    self.assertFalse((ROOT / "novel_pipeline").exists())
    self.assertFalse((ROOT / "Deep Sea Embers" / "novel_pipeline").exists())
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    self.assertEqual(project["tool"]["setuptools"]["packages"]["find"]["include"], ["novel_engine*"])

# tests/test_engine_config.py
def test_every_registered_novel_loads_and_its_helpers_exist(self):
    # ทุกเรื่องใน 00_Config/novel_registry.json (เก้าเรื่อง ไม่ใช่หก): load_app_config สำเร็จ
    # และไฟล์ .py ทุกไฟล์ที่ provider ใดก็ตามอ้าง มีอยู่จริง
    ...
```

ถ้า `tests/test_engine_config.py` มีเทสต์ที่ทำอย่างเดียวกันกับหกเรื่องอยู่แล้ว ให้ขยายข้อนั้นเป็นทุกเรื่องในทะเบียนแทนการเพิ่มข้อใหม่ และใน `tests/test_engine_layout.py` ลบบรรทัดที่อนุญาตชื่อ `AppPaths` และ `load_workspace_config`

- [ ] **Step 2: รันให้เห็นว่าล้ม**

Run: `python3 -m unittest tests.test_engine_layout tests.test_engine_config`
Expected: `test_no_tracked_python_file_imports_the_old_engine` ล้มพร้อมรายชื่อไฟล์, `test_the_old_package_is_gone` ล้ม, `test_no_unreferenced_top_level_names` ล้มที่สองชื่อแฝง

- [ ] **Step 3: ลบไฟล์ในรายการ Delete ด้วย `git rm` แก้ `pyproject.toml:17` เป็น `include = ["novel_engine*"]` และลบชื่อแฝงสองชื่อ**

ถ้า `test_no_tracked_python_file_imports_the_old_engine` ยังรายงานไฟล์นอกรายการ Delete ให้หยุดและรายงาน ห้ามลบเพิ่มเอง

- [ ] **Step 4: รันชุดเทสต์ และตรวจว่าไม่มีอะไรพึ่งเครื่องเดิม**

Run: คำสั่งตรวจสามคำสั่ง, `python3 -m novel_engine --help`, และ `git grep -n "novel_pipeline" -- '*.py' '*.toml' '*.yml' '*.yaml' '*.json' ':!tests/golden' ':!MoonRead' ':!07_Reports' ':!*/07_Reports/*'`
Expected: เทสต์ผ่านทั้งหมด `--help` แสดงแปดคำสั่ง ผล `git grep` เหลือเฉพาะรายการที่ Task 3 ระบุไว้ (ไม่รวมสคริปต์เก็บค่า) และสตริง URL `local.novel-pipeline.invalid` ในตัวเชื่อม OpenRouter

- [ ] **Step 5: Commit**

```bash
git add -A novel_pipeline 'Deep Sea Embers' 'Infinite Regressor Stories/scripts' pyproject.toml novel_engine tests
git commit -m "Delete the old engine and the files that depended on it"
```

### Task 6: แก้ข้อความในคู่มือที่เป็นเท็จหลังลบ

**Files:**
- Modify: `ARCHITECTURE.md`, `NOVEL_OPERATOR_GUIDE.md`, `README.md`, `.agents/skills/novel-verify/references/features/README.md`, `glossary.md`, `new-novel-setup.md`, `preflight-status-recovery.md`, `provider-routing.md`, `repair-chapter.md`, `translate-batch.md`, `workspace-health.md` (แปดไฟล์หลังอยู่ในโฟลเดอร์เดียวกัน)
- Test: `tests/test_engine_layout.py`

**Interfaces:**
- Consumes: ชื่อไฟล์เทสต์จาก Task 2 และรายการที่ถูกลบจาก Task 5

ขอบเขตคือแก้ให้ไม่เป็นเท็จ ไม่เขียนคู่มือใหม่ (การเขียนใหม่อยู่ในแผนถัดไป) ห้ามแก้ `AGENTS.md` รายการบรรทัดอยู่ในผลสำรวจ `docs-and-skills.md` ข้อ 3 และ `engine-references.md` ข้อ 1.6, 1.7 และ 2.6

กติกา:

- รูปคำสั่ง `python -m novel_pipeline.cli` ทุกแห่งเปลี่ยนเป็น `novel-pipeline` ห้ามใช้ `python -m novel_engine.cli`
- ชื่อแพ็กเกจและเส้นทาง `novel_pipeline/…` เปลี่ยนเป็นของ `novel_engine` ตามตารางชื่อโมดูลในผลสำรวจ `engine-references.md` ข้อ 1.9 ข้อความที่บรรยายไฟล์ซึ่งถูกลบและไม่มีสิ่งแทน (เช่นตัวเชื่อมใน `Deep Sea Embers/novel_pipeline/`, `pipeline.py`) ให้ลบประโยคนั้น
- บรรทัดที่สั่งคำสั่งซึ่งไม่มีแล้ว (`inspect-block`, `rerun-block`, `scan-terms`, `approve-terms`, `report …`) ให้ลบ ไฟล์ที่ลบแล้วไม่เหลือวิธีทำ ให้ใส่หนึ่งประโยคบอกวิธีที่ใช้ได้วันนี้: `glossary.md` คือ ศัพท์ที่เก็บได้อยู่ใน `glossary_proposed.json` ของรอบรัน การอนุมัติคือการแก้โน้ตใน `01_Glossary/` ของเรื่อง, `repair-chapter.md` คือ รันขอบเขตเดิมอีกครั้งด้วย `lean-run --resume` หรือ `resume` ซึ่งใช้ checkpoint ที่ข้อมูลเข้าไม่เปลี่ยน
- ชื่อเทสต์ที่ถูกย้ายหรือลบ (`test_opencode_provider`, `test_workspace_routing`, `test_xszj_adapter`, `test_workspace_health`, `test_semantic_detection`, `python test_translation.py` ใน Deep Sea Embers) เปลี่ยนเป็นชื่อโมดูลใหม่ใน `tests/` หรือลบเมื่อไม่มีสิ่งแทน
- ข้อความเรื่อง Windows ใน `preflight-status-recovery.md:17,20` ให้ลบ
- `README.md` เพิ่มหนึ่งบรรทัดในส่วนติดตั้ง: หลังดึงการเปลี่ยนแปลงนี้ให้รัน `pip install -e .` อีกครั้ง เพื่อให้คำสั่ง `novel-pipeline` ชี้ที่แกนใหม่
- ห้ามเปลี่ยนเลขหัวข้อของ `NOVEL_OPERATOR_GUIDE.md` เพราะคู่มือย่อยอ้างเป็น §1 ถึง §5
- ไฟล์ใน `00_Templates/` ของแต่ละเรื่องไม่แก้ (ถูกลบในแผนถัดไป)

- [ ] **Step 1: เขียนเทสต์ที่ล้ม**

```python
# tests/test_engine_layout.py
def test_guides_do_not_point_at_the_old_engine(self):
    guides = [ROOT / "ARCHITECTURE.md", ROOT / "NOVEL_OPERATOR_GUIDE.md", ROOT / "README.md",
              *sorted((ROOT / ".agents" / "skills").rglob("*.md"))]
    gone = ("novel_pipeline", "inspect-block", "rerun-block", "scan-terms", "approve-terms",
            "test_translation.py", "novel_engine.cli")
    found = [(path.relative_to(ROOT).as_posix(), word) for path in guides
             for word in gone if word in path.read_text(encoding="utf-8")]
    self.assertEqual(found, [])
```

- [ ] **Step 2: รันให้เห็นว่าล้ม**

Run: `python3 -m unittest tests.test_engine_layout`
Expected: ล้มพร้อมรายการไฟล์และคำ

- [ ] **Step 3: แก้ไฟล์ตามกติกา**

- [ ] **Step 4: รันชุดเทสต์ และตรวจว่าทุกคำสั่งที่คู่มือยกตัวอย่างมีอยู่จริง**

Run: คำสั่งตรวจสามคำสั่ง และสำหรับคำสั่งย่อยทุกตัวที่ปรากฏในไฟล์ที่แก้ `python3 -m novel_engine <คำสั่งย่อย> --help`
Expected: ผ่านทั้งหมด ทุก `--help` จบด้วย 0

- [ ] **Step 5: Commit**

```bash
git add ARCHITECTURE.md NOVEL_OPERATOR_GUIDE.md README.md .agents tests/test_engine_layout.py
git commit -m "Correct the guides where deleting the old engine made them wrong"
```

---

## การตรวจหลัง Task สุดท้าย (ผู้คุมทำเอง)

1. `python3 scripts/verify.py` ผ่าน โดยเชื่อม `MoonRead/node_modules` จาก checkout หลักระหว่างรัน แล้วถอดออก
2. `python3 -m novel_engine.replay compare --data-root <checkout หลัก>` ได้ `compared: 56` ไม่มีความต่าง และ stderr ไม่มีบรรทัด "an earlier entry is still at" ตามด้วย `crosscheck` ที่ได้ 31 / 38 / 0 เท่าเดิม ชุดอ้างอิงและสำเนาสำรองสองชุดใต้ `04_Work/replay/` ของ checkout หลักต้องเหมือนเดิมทุกไฟล์
3. สร้าง wheel ลงโฟลเดอร์ชั่วคราว ตรวจว่า `entry_points.txt` ชี้ `novel_engine.cli:main` ไม่มีไฟล์ของ `novel_pipeline` และมีไฟล์แม่แบบครบ 15 ไฟล์
4. เจ้าของรันแปลจริงหนึ่งตอนจาก branch นี้ (มีค่าใช้จ่าย) ผู้คุมตรวจรายงานรอบรัน ผลตัวตรวจผลแปล และ Sentinel ของตอนนั้น
5. เปิด PR คำอธิบายต้องมี: ข้อตัดสินในแผนนี้, เทสต์ที่เลิกและเหตุผล, ข้อค้นพบสำหรับเจ้าของจาก Task 2, ขั้นที่เจ้าของต้องทำหลัง merge (`pip install -e .`), และสิ่งที่เลื่อนไปแผนถัดไป
