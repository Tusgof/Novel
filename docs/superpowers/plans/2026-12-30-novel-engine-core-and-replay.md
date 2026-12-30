# แกนใหม่ `novel_engine` และการพิสูจน์ผลเท่าเดิม (PR ที่ 1) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** สร้างแกนแปลชุดเล็ก `novel_engine/` ข้างเครื่องเดิม และพิสูจน์โดยไม่เรียก provider ว่าแกนใหม่ให้ผลเท่าเครื่องเดิมทุกตอนในชุดอ้างอิง

**Architecture:** สร้างตัวเล่นซ้ำก่อน แล้วใช้เครื่องเดิมสร้างชุดอ้างอิงจากบันทึกการรันจริงในเครื่อง จากนั้นยกโค้ดของ Lean เข้า `novel_engine/` ทีละชั้นโดยไม่เปลี่ยนพฤติกรรม แล้วเล่นซ้ำชุดเดิมด้วยแกนใหม่เพื่อเทียบ คำสั่ง `novel-pipeline` ยังชี้เครื่องเดิมตลอด PR นี้ แกนใหม่เรียกด้วย `python3 -m novel_engine`

**Tech Stack:** Python 3.11 ขึ้นไป (CI ใช้ 3.14), PyYAML, `unittest` และ `unittest.mock` จากไลบรารีมาตรฐาน

**Spec:** `docs/superpowers/specs/2026-12-30-engine-rebuild-and-folder-cleanup-design.md` ข้อ 2, 3 และ 5 แผนนี้ครอบคลุมเฉพาะส่วนที่ 1 ส่วนที่ 2 ถึง 4 มีแผนของตัวเองหลัง PR นี้ merge

## Global Constraints

- ระบบปฏิบัติการ: macOS บนเครื่องเจ้าของ และ Linux บน CI เท่านั้น ห้ามมีโค้ดเฉพาะ Windows ใน `novel_engine/`
- Dependency: `PyYAML>=6.0` เท่านั้น ห้ามเพิ่ม
- ห้ามเรียก provider และห้ามดึงต้นฉบับจากเว็บตลอดงานนี้ ทุกเทสต์และทุกการเล่นซ้ำใช้คำตอบที่เขียนขึ้นเองหรือที่บันทึกไว้
- ห้ามเปลี่ยนโมเดล เส้นทาง provider ข้อความ prompt จำนวนขั้นตอนแปล และพฤติกรรมตัวตรวจ ไฟล์ใน `scripts/` และ `prompts/` ห้ามแก้ใน PR นี้
- ห้ามแก้ไฟล์ใน `<เรื่อง>/.system/` อ่านได้อย่างเดียว และอ่านได้หลังเจ้าของเปิดสิทธิ์เท่านั้น ห้ามหาทางอ้อม
- ข้อมูลในเครื่อง (`03_Raw`, `04_Work`, `05_Output`, `06_Logs`) ห้ามหาย ถูกเขียนทับ หรือเข้า Git การเล่นซ้ำเขียนได้เฉพาะใต้ `04_Work/replay/` ที่ระดับบนสุดของ checkout หลัก ซึ่ง Git ไม่ติดตามอยู่แล้ว และจะกลายเป็น `local/replay/` ในส่วนที่ 3
- งานค้างของเจ้าของใน checkout หลัก (`AGENTS.md`, `00_Config/novel_registry.json`, `I Have a Safe City/`) ห้ามแก้ ทับ stash หรือ commit
- ทำงานใน worktree ของ branch `refactor/novel-engine` ซึ่งแตกจาก `main` และมีเอกสารออกแบบอยู่แล้ว PR ต้องให้เจ้าของอนุมัติ ห้ามอนุมัติเอง ห้าม push หรือเปิด PR ก่อนเจ้าของสั่ง
- ชื่อที่ห้ามเปลี่ยน: โฟลเดอร์ `scripts/`, ตัวแปร `NOVEL_PIPELINE_TRACE_DIR`, `NOVEL_PIPELINE_TRACE_CONTEXT`, `NOVEL_PIPELINE_PROVIDER_USAGE_FILE`, ตัวแปร `NOVEL_SENTINEL_*`, schema `novel.lean-run.v1` และ `novel.provider-trace.v1`, ชื่อไฟล์ `lean_run_report.json`, `lean_experiment_report.json`, `chapter_result.json`
- ไฟล์ที่ Git ติดตามห้ามมีเส้นทางเฉพาะเครื่อง เพราะ `scripts/verify.py` ตรวจข้อนี้
- เกณฑ์ชุดอ้างอิง: อย่างน้อย 20 ตอน จากอย่างน้อย 3 เรื่อง และมีตอนที่ถูกกักอย่างน้อย 1 ตอน ถ้าไม่ถึงหลังกู้สภาพจากประวัติ Git ให้หยุดและรายงานเจ้าของ

## Review Focus

1. บันทึกของรอบที่ provider ล้มแล้วลองใหม่ มีรายการที่ `returncode` ไม่เป็น 0 ตัวปลอมต้องคืนความล้มเหลวตามลำดับที่บันทึก และต้องไม่หน่วงเวลา (เทสต์ใน Task 1)
2. รอบที่ถูกสั่งรันต่อ มีคำถามเดียวกันถูกบันทึกหลายครั้งด้วยคำตอบต่างกัน ตัวปลอมต้องคืนตามลำดับเวลาที่บันทึก (เทสต์ใน Task 1)
3. โฟลเดอร์บันทึกมีไฟล์ JSON เสีย ไฟล์ที่ไม่ใช่บันทึก หรือรายการที่ไม่ระบุตอน ตัวอ่านต้องข้ามและนับจำนวน ไม่ล้ม (เทสต์ใน Task 1)
4. การเล่นซ้ำพยายามเรียก provider จริง หรือเขียนลงข้อมูลจริง ต้องถูกหยุดทันทีและรายงาน ข้อมูลใน checkout หลักต้องเหมือนเดิมทุกไฟล์ (เทสต์ใน Task 2 และ 3)
5. ตอนที่ต้นฉบับหายไปจากเครื่องแล้ว หรือการตั้งค่าของเรื่องโหลดไม่ได้ ต้องถูกบันทึกเป็น "เล่นซ้ำไม่ได้" เฉพาะตอนนั้น ตอนอื่นในรอบเดียวกันต้องเล่นต่อ (เทสต์ใน Task 3)

---

## โครงไฟล์

| ไฟล์ใหม่ | หน้าที่ | ที่มา |
| --- | --- | --- |
| `novel_engine/paths.py` | `CODE_ROOT`, `shared_prompts_dir()`, `find_repo_root()` | ใหม่ |
| `novel_engine/types.py`, `files.py`, `text_utils.py`, `artifacts.py`, `prompts.py`, `logging.py` | ชนิดข้อมูลและเครื่องมือพื้นฐาน | ไฟล์ชื่อเดียวกันใน `novel_pipeline/` |
| `novel_engine/glossary.py` | โหลดคลังศัพท์และเลือกคำที่ไม่ซ้อนกัน | `glossary_support.py` |
| `novel_engine/config.py` | โหลดการตั้งค่ารายเรื่อง | `config.py` |
| `novel_engine/providers/base.py`, `trace.py` | ตัวเรียก provider และการบันทึก | `providers/` |
| `novel_engine/stages/translate.py`, `refine.py`, `qa.py`, `format.py`, `helpers.py` | ขั้นแปลแต่ละขั้น | `stages/` |
| `novel_engine/source.py` | โหลดต้นฉบับและหั่น block | `pipeline.py` |
| `novel_engine/checks.py` | ซ่อมหมายเหตุอักษรต้นฉบับ ตรวจรูปแบบหลังจัดหน้า | `pipeline.py` |
| `novel_engine/titles.py` | หาชื่อตอนที่ใช้ในไฟล์ผลแปล | `pipeline.py` |
| `novel_engine/novel_rules.py` | กฎเฉพาะเรื่องทั้งหมดที่ยังฝังในโค้ด | `pipeline.py`, `lean.py` |
| `novel_engine/run/checkpoints.py`, `routes.py`, `glossary_terms.py`, `chapter.py`, `gate.py`, `batch.py` | สายแปลของ Lean | `lean.py` |
| `novel_engine/fetch.py`, `adapters/` | ดึงต้นฉบับและตัวเชื่อมเว็บ | `stages/fetch.py`, `adapters/` |
| `novel_engine/preflight.py`, `project_setup.py`, `templates/` | ตรวจก่อนรัน ตั้งเรื่องใหม่ | ไฟล์ชื่อเดียวกัน และแม่แบบของเรื่องต้นแบบ |
| `novel_engine/title_tool.py` | แปลชื่อตอน | `Deep Sea Embers/scripts/translate_chapter_titles.py` |
| `novel_engine/cli.py`, `__main__.py` | 7 คำสั่ง | `cli.py` |
| `novel_engine/replay/` | ตัวเล่นซ้ำ | ใหม่ |
| `tests/` | เทสต์ของแกนใหม่ทั้งหมด | ใหม่ และเทสต์เดิมที่ย้ายเป้า |

`tests/__init__.py` ต้องมี เพื่อให้ `python3 -m unittest discover -b` ที่ระดับบนสุดพบเทสต์ในโฟลเดอร์นี้โดยไม่ต้องแก้ `scripts/verify.py`

## กฎการยกโค้ด (ใช้กับ Task 4 ถึง 8)

1. คัดลอกโค้ดตามตารางของแต่ละ Task แล้วเปลี่ยน import จาก `novel_pipeline.` เป็น `novel_engine.` เท่านั้น ห้ามแก้ตรรกะ ข้อความ error ข้อความที่พิมพ์ คีย์ JSON และข้อความ prompt
2. ชื่อที่ขึ้นต้นด้วย `_` และถูกเรียกข้ามไฟล์ ให้ตัด `_` ออกตามตารางของ Task นั้น ชื่ออื่นคงเดิม
3. ลบโค้ด Windows: `files.py` สาขา `os.name == "nt"` สองจุด, `config.py` ฟังก์ชันที่หาคำสั่งผ่าน PATHEXT (ใช้ชื่อคำสั่งตามที่เขียนในการตั้งค่า), `providers/base.py` การประมาณความยาวคำสั่งและตัวห่อ Unicode ทั้งหมด การแปลง `\` เป็น `/` ในเส้นทาง helper ของ `config.py` ต้องคงไว้ เพราะไฟล์การตั้งค่าเดิมอาจเขียนแบบนั้น
4. Task 4 ถึง 8 คัดลอกทั้งไฟล์ การลบของที่ไม่ถูกใช้ทำครั้งเดียวใน Task 9 หลังมีคำสั่งครบ: ลบทุกฟังก์ชันและคลาสระดับบนสุดที่ไม่ถูกอ้างถึงใน `novel_engine/` หรือ `tests/` ทำซ้ำจนเทสต์ `test_no_unreferenced_top_level_names` ผ่าน ยกเว้น `_run_provider_process` และ `redact_secrets` ซึ่ง `scripts/opencode_provider_shim.py` จะมาใช้ใน PR ที่ 2
5. ทุกจุดที่เครื่องเดิมใช้ `config.workspace.root.parent` ให้ใช้ `find_repo_root(config.workspace.root)` ทุกจุดที่ใช้ `ROOT / "prompts" / "lean"` ให้ใช้ `shared_prompts_dir()`

---

### Task 1: ตัวอ่านบันทึกและตัวปลอม provider

**Files:**
- Create: `novel_engine/__init__.py`, `novel_engine/replay/__init__.py`, `novel_engine/replay/recorded.py`, `novel_engine/replay/fake_provider.py`, `tests/__init__.py`
- Modify: `pyproject.toml` (เปลี่ยน `include` เป็น `["novel_pipeline*", "novel_engine*"]` บรรทัด `novel-pipeline = ...` ห้ามแก้)
- Test: `tests/test_replay_fake_provider.py`

**Interfaces:**
- Produces:

```python
# novel_engine/replay/recorded.py
@dataclass(frozen=True)
class RecordedCall:
    stage: str
    prompt_sha256: str      # request.user_prompt_sha256 ของบันทึก
    stdout: str
    stderr: str
    returncode: int
    recorded_at: str
    chapter_id: str         # context.chapter_id หรือ "" ถ้าไม่มี
    provider: str
    model: str
    usage: dict
    path: Path

def load_recorded_calls(trace_dir: Path, *, chapter_id: str | None = None) -> tuple[list[RecordedCall], int]:
    """คืน (รายการเรียงตาม recorded_at แล้วตามชื่อไฟล์, จำนวนไฟล์ที่ข้าม)"""

# novel_engine/replay/fake_provider.py
class ReplayMiss(RuntimeError): ...            # มี .stage, .prompt_sha256, .call_index
class RealProviderCallAttempted(RuntimeError): ...

class ReplayProvider:
    def __init__(self, calls: list[RecordedCall]) -> None: ...
    served: list[dict]      # [{"stage": ..., "prompt_sha256": ...}] ตามลำดับที่ถูกถาม
    misses: list[dict]      # [{"stage": ..., "prompt_sha256": ..., "call_index": ...}]
    def answer(self, *, stage: str, prompt: str) -> RecordedCall: ...
    def unused(self) -> int: ...
```

- [ ] **Step 1: เขียนเทสต์ที่ยังไม่ผ่าน**

```python
# tests/test_replay_fake_provider.py
def _record(directory, *, stage, prompt, stdout, returncode=0, at, chapter="ch001"):
    event = {"schema": "novel.provider-trace.v1", "recorded_at": at, "stage": stage,
             "provider": "p", "model": "m", "context": {"chapter_id": chapter},
             "request": {"user_prompt_sha256": hashlib.sha256(prompt.encode("utf-8")).hexdigest()},
             "response": {"stdout": stdout, "stderr": "", "returncode": returncode, "usage": {}}}
    (directory / f"{at.replace(':', '')}_{uuid.uuid4().hex}.json").write_text(json.dumps(event), encoding="utf-8")

class ReplayProviderTests(unittest.TestCase):
    def test_same_prompt_is_answered_in_recorded_order(self):
        # บันทึก 2 รายการ คำถามเดียวกัน เวลาต่างกัน: ครั้งแรก returncode 1 ครั้งที่สอง stdout "ok"
        calls, skipped = load_recorded_calls(directory)
        provider = ReplayProvider(calls)
        self.assertEqual(provider.answer(stage="refinement", prompt="Q").returncode, 1)
        self.assertEqual(provider.answer(stage="refinement", prompt="Q").stdout, "ok")
        self.assertEqual(provider.unused(), 0)

    def test_unknown_prompt_misses_and_poisons_later_calls(self):
        with self.assertRaises(ReplayMiss) as caught:
            provider.answer(stage="refinement", prompt="changed")
        self.assertEqual(caught.exception.call_index, 0)
        with self.assertRaises(ReplayMiss):
            provider.answer(stage="refinement", prompt="Q")   # คำถามที่มีอยู่ก็ต้องไม่ตอบแล้ว
        self.assertEqual(len(provider.misses), 2)

    def test_same_prompt_under_another_stage_is_a_miss(self): ...

    def test_broken_and_foreign_files_are_skipped_and_counted(self):
        # ไฟล์ JSON เสีย 1, ไฟล์ schema อื่น 1, ไฟล์ .usage-*.json 1, บันทึกถูกต้อง 1
        calls, skipped = load_recorded_calls(directory)
        self.assertEqual((len(calls), skipped), (1, 3))

    def test_chapter_filter_keeps_only_that_chapter(self):
        calls, _ = load_recorded_calls(directory, chapter_id="ch002")
        self.assertEqual([c.chapter_id for c in calls], ["ch002"])
```

- [ ] **Step 2: รันให้เห็นว่าไม่ผ่าน**

Run: `python3 -m unittest tests.test_replay_fake_provider -v`
Expected: ERROR `ModuleNotFoundError: No module named 'novel_engine.replay.recorded'`

- [ ] **Step 3: เขียน `recorded.py` และ `fake_provider.py` ตาม Interfaces**

`answer` เทียบด้วยคู่ `(stage, sha256 ของ prompt แบบ UTF-8)` และเก็บคิวต่อคู่ตามลำดับเวลา เมื่อพลาดครั้งแรก ทุกการเรียกหลังจากนั้นต้อง raise `ReplayMiss` เพราะเครื่องอาจจับ error แล้วลองเส้นทางสำรอง

- [ ] **Step 4: รันให้ผ่าน**

Run: `python3 -m unittest tests.test_replay_fake_provider -v`
Expected: `OK` 5 เทสต์

- [ ] **Step 5: Commit**

```bash
git add pyproject.toml novel_engine tests
git commit -m "Add recorded-call reader and replay provider"
```

---

### Task 2: พื้นที่จำลองและการเล่นซ้ำหนึ่งตอน

**Files:**
- Create: `novel_engine/replay/engines.py`, `novel_engine/replay/sandbox.py`, `novel_engine/replay/chapter_replay.py`, `tests/support.py`, `tests/replay_fixture.py`
- Test: `tests/test_replay_chapter.py`

**Interfaces:**
- Consumes: `RecordedCall`, `load_recorded_calls`, `ReplayProvider`, `ReplayMiss`, `RealProviderCallAttempted` จาก Task 1
- Produces:

```python
# engines.py
@dataclass(frozen=True)
class EngineHandle:
    name: str                       # "novel_pipeline" หรือ "novel_engine"
    main: Callable[[list[str]], int]
    runner_cls: type                # ProviderRunner
    response_cls: type              # ProviderResponse
    execution_error_cls: type       # ProviderExecutionError
    providers_module: ModuleType    # โมดูล providers.base ของเครื่องนั้น
    shared_root_owner: ModuleType   # โมดูลที่ถือค่ารากของ prompt กลาง
    shared_root_attr: str           # "ROOT" สำหรับเครื่องเดิม, "CODE_ROOT" สำหรับแกนใหม่

def load_engine(name: str) -> EngineHandle   # ชื่ออื่น raise ValueError

# sandbox.py
@dataclass(frozen=True)
class Sandbox:
    root: Path
    novel_root: Path
    config_path: Path
    inputs: str                     # "worktree" หรือ commit sha ที่ใช้กู้

def build_sandbox(*, data_root: Path, code_root: Path, novel_folder: str,
                  chapter_ids: list[str], dest: Path, tracked_at: str | None = None) -> Sandbox
def commit_before(data_root: Path, iso_time: str) -> str | None

# chapter_replay.py
@dataclass
class ChapterOutcome:
    novel_id: str; run_id: str; chapter_id: str; engine: str; inputs: str
    replayable: bool; reason: str
    status: str; error: str; sentinel_counts: dict
    served: list[dict]; staged_sha256: str
    unused_records: int; skipped_records: int
    def to_dict(self) -> dict: ...

def replay_chapter(*, engine: EngineHandle, sandbox: Sandbox, trace_dir: Path, run_id: str,
                   chapter_id: str, novel_id: str, out_dir: Path) -> ChapterOutcome

# tests/support.py
ROOT: Path                          # รากของ repo
CONFIGS: tuple[str, ...]            # คัดลอกค่า WorkspaceRoutingTests.CONFIGS จาก test_workspace_routing.py
def snapshot(root: Path, *, skip: Path | None = None) -> dict[str, tuple[int, int]]   # {relpath: (size, mtime_ns)}

# tests/replay_fixture.py
@dataclass
class FixtureRun:
    data_root: Path; novel_folder: str; novel_id: str; run_id: str; chapter_ids: list[str]
def build_recorded_fixture(root: Path, engine: EngineHandle) -> FixtureRun
```

**ข้อตัดสินใจที่ผู้ลงมือต้องทำตาม**

- `load_engine("novel_pipeline")` ใช้ `novel_pipeline.lean.main`, `novel_pipeline.providers.base`, `novel_pipeline.types.ProviderResponse` และรากของ prompt กลางคือ `novel_pipeline.lean.ROOT` ส่วน `"novel_engine"` ใช้ `novel_engine.run.batch.main` และ `novel_engine.paths.CODE_ROOT` ซึ่งยังไม่มีจนถึง Task 6 ให้ import ภายในฟังก์ชัน
- พื้นที่จำลองมีรูปเหมือน repo: `<dest>/scripts/` (คัดลอกไฟล์ `.py` ระดับบนสุดของ `code_root/scripts/`), `<dest>/00_Config/` (คัดลอกทุกไฟล์จาก `code_root/00_Config/`), `<dest>/prompts/lean/`, และ `<dest>/<novel_folder>/` ที่มี `.system/`, `01_Glossary/`, `prompts/`, `RESEARCH_PROFILE.yaml`, `NOVEL_PROFILE.yaml` เท่าที่มี พร้อม `03_Raw/<ตอน>/` และ `04_Work/<ตอน>/title.json` ของตอนที่ระบุ ห้ามใช้ symlink เพราะตัวตรวจขอบเขต helper จะปฏิเสธ
- เมื่อ `tracked_at` เป็น `None` ทุกอย่างคัดลอกจากไฟล์ปัจจุบัน เมื่อเป็น commit ไฟล์ที่ Git ติดตามใต้ `<novel_folder>/.system`, `01_Glossary`, `prompts` และ `prompts/lean` ให้ดึงจาก commit นั้นด้วย `git -C <data_root> archive` ไฟล์ที่ Git ไม่ติดตามยังคัดลอกจากไฟล์ปัจจุบัน
- `replay_chapter` เรียก `engine.main` ด้วย `["--config", <config ในพื้นที่จำลอง>, "--chapters", <ตอน>, "--run-id", <run>, "--mode", "production", "--checkpoint-dir", <novel_root>/04_Work/_lean_runs/<run>--<ตอน>]` หนึ่งตอนต่อหนึ่งครั้ง
- ระหว่างเรียก ต้องแทนสิ่งต่อไปนี้ แล้วคืนค่าเดิมเมื่อจบ: `engine.runner_cls.run` ด้วยฟังก์ชันที่ถาม `ReplayProvider` แล้วสร้าง `response_cls(provider=self.spec.name, model=request.model or self.spec.default_model, stage=request.stage, command=("replay",), stdout=..., stderr=..., returncode=...)` และ raise `execution_error_cls` เมื่อ `check=True` กับ `returncode` ไม่เป็น 0, `engine.providers_module._run_provider_process` และ `socket.socket.connect` ด้วยฟังก์ชันที่ raise `RealProviderCallAttempted`, `engine.providers_module.time.sleep` ด้วยฟังก์ชันว่าง, ค่ารากของ prompt กลางด้วย `sandbox.root`, `os.environ` ทั้งชุด, และ stdout ไปที่ `out_dir/engine.log`
- ผลของตอนอ่านจาก `lean_run_report.json` ใน checkpoint: ถ้า `chapters` มีรายการ ใช้ `status`, `error` และ `sentinel.counts` ของรายการนั้น ถ้าไม่มี ใช้ `status` และ `error` ของรายงาน ข้อความ error ให้แทน `str(sandbox.root)` ด้วย `<WS>` ก่อนเก็บ
- `replayable` เป็น `False` พร้อม `reason` เมื่อ: ไม่มีบันทึกของตอนนั้น (`no_trace_records`), ตัวปลอมพลาด (`prompt_mismatch:<stage>#<call_index>`), `engine.main` raise (`engine_error:<ชื่อชนิด>`) ตัวกันการเรียกจริงต้องนับจำนวนครั้งที่ถูกเรียก เมื่อตัวนับมากกว่า 0 ให้ `reason` เป็น `real_call_attempted` ไม่ว่าเครื่องจะจับ exception ไว้หรือไม่
- เขียน `out_dir/chapter.json` จาก `to_dict()` และคัดลอกไฟล์ที่พักไว้เป็น `out_dir/staged.md` แบบไบต์ต่อไบต์เมื่อมี
- `build_recorded_fixture` สร้าง repo จำลองใน `root` โดยใช้ `.system` ของ `One Hit Kill Swordmaster` (เทสต์เดิมใช้แบบเดียวกัน) ในโฟลเดอร์ชื่อเดียวกับที่ registry ระบุ เพื่อให้ Sentinel หาเรื่องเจอ ต้นฉบับที่เขียนขึ้นเอง 2 ตอน แล้วรัน `engine.main` จริงหนึ่งรอบโดยแทน `runner_cls.run` ด้วยตัวตอบตามบท ซึ่งเรียก `engine.providers_module.write_provider_trace` ทุกครั้ง คำตอบ QA ของ `ch001` คือ `PASS: Exact source preserved.` ของ `ch002` คือ `FAIL: meaning changed.` ห้ามมีเนื้อหานิยายจริง

- [ ] **Step 1: เขียนเทสต์ที่ยังไม่ผ่าน**

```python
# tests/test_replay_chapter.py
class ChapterReplayTests(unittest.TestCase):
    def setUp(self):
        self.engine = load_engine("novel_pipeline")
        self.fixture = build_recorded_fixture(self.tmp / "data", self.engine)

    def _replay(self, chapter_id, name="a"):
        sandbox = build_sandbox(data_root=self.fixture.data_root, code_root=ROOT,
                                novel_folder=self.fixture.novel_folder, chapter_ids=[chapter_id],
                                dest=self.tmp / name / "ws")
        trace = self.fixture.data_root / self.fixture.novel_folder / "04_Work/_lean_runs" / self.fixture.run_id / "trace"
        return replay_chapter(engine=self.engine, sandbox=sandbox, trace_dir=trace, run_id=self.fixture.run_id,
                              chapter_id=chapter_id, novel_id=self.fixture.novel_id, out_dir=self.tmp / name / "out")

    def test_replay_reproduces_the_recorded_run(self):
        outcome = self._replay("ch001")
        self.assertTrue(outcome.replayable, outcome.reason)
        self.assertEqual(outcome.unused_records, 0)
        recorded = (self.fixture.data_root / self.fixture.novel_folder / "04_Work/_lean_runs"
                    / self.fixture.run_id / "_staged_output/ch001/ch001.md").read_bytes()
        self.assertEqual((self.tmp / "a/out/staged.md").read_bytes(), recorded)

    def test_quality_failure_replays_as_quarantined(self):
        outcome = self._replay("ch002")
        self.assertTrue(outcome.replayable, outcome.reason)
        self.assertEqual(outcome.status, "quarantined")
        self.assertEqual(outcome.staged_sha256, "")

    def test_two_replays_are_identical(self):
        self.assertEqual(self._replay("ch001", "a").to_dict(), self._replay("ch001", "b").to_dict())

    def test_changed_glossary_is_unreplayable_not_a_crash(self):
        # เพิ่มคำใน 01_Glossary ของ data root ให้ตรงกับคำในต้นฉบับ ch001 ก่อนสร้างพื้นที่จำลอง
        outcome = self._replay("ch001")
        self.assertFalse(outcome.replayable)
        self.assertTrue(outcome.reason.startswith("prompt_mismatch:literal_translation#"))

    def test_real_provider_call_is_refused(self):
        # แทน ReplayProvider.answer ให้เรียก engine.providers_module._run_provider_process
        outcome = self._replay("ch001")
        self.assertEqual(outcome.reason, "real_call_attempted")

    def test_replay_leaves_the_data_root_untouched(self):
        before = snapshot(self.fixture.data_root)
        self._replay("ch001"); self._replay("ch002", "b")
        self.assertEqual(snapshot(self.fixture.data_root), before)

    def test_error_text_hides_the_sandbox_path(self):
        # ลบ 03_Raw/ch001 ในพื้นที่จำลองก่อนเล่นซ้ำ
        self.assertNotIn(str(self.tmp), outcome.error)

class SandboxTests(unittest.TestCase):
    def test_tracked_at_restores_tracked_files_from_that_commit(self):
        # data root เป็น git repo: commit A มี glossary 1 คำ, commit B เพิ่มคำที่สอง
        sandbox = build_sandbox(..., tracked_at=commit_a)
        self.assertEqual(sandbox.inputs, commit_a)
        self.assertEqual(len(list((sandbox.novel_root / "01_Glossary").rglob("*.md"))), 1)

    def test_commit_before_returns_the_last_commit_at_or_before_the_time(self): ...
```

- [ ] **Step 2: รันให้เห็นว่าไม่ผ่าน**

Run: `python3 -m unittest tests.test_replay_chapter -v`
Expected: ERROR `ModuleNotFoundError: No module named 'novel_engine.replay.engines'`

- [ ] **Step 3: เขียน `engines.py`, `sandbox.py`, `chapter_replay.py` และ `tests/replay_fixture.py` ตาม Interfaces และข้อตัดสินใจข้างต้น**

- [ ] **Step 4: รันให้ผ่าน**

Run: `python3 -m unittest tests.test_replay_chapter -v`
Expected: `OK` 9 เทสต์

- [ ] **Step 5: Commit**

```bash
git add novel_engine/replay tests
git commit -m "Replay one recorded chapter inside an isolated sandbox"
```

---

### Task 3: สร้างชุดอ้างอิงด้วยเครื่องเดิม และด่านตรวจ

**เงื่อนไขก่อนเริ่ม:** เจ้าของเปิดสิทธิ์อ่าน `<เรื่อง>/.system/` แล้ว ถ้ายังอ่านไม่ได้ ให้หยุดและแจ้งเจ้าของ

**Files:**
- Create: `novel_engine/replay/runs.py`, `novel_engine/replay/reference.py`, `novel_engine/replay/__main__.py`
- Test: `tests/test_replay_reference.py`

**Interfaces:**
- Consumes: ทุกอย่างจาก Task 2
- Produces:

```python
# runs.py
@dataclass(frozen=True)
class RecordedRun:
    novel_folder: str; novel_id: str; run_id: str; run_dir: Path
    started_at: str
    chapters: list[dict]            # [{"chapter_id", "status", "error"}] จากรายงานที่บันทึก
def discover_runs(data_root: Path, registry_path: Path) -> list[RecordedRun]

# reference.py
def build_reference(*, data_root: Path, code_root: Path, out_root: Path, engine_name: str = "novel_pipeline",
                    tracked_at: str = "auto", novels: list[str] | None = None) -> dict
def crosscheck(*, data_root: Path, out_root: Path) -> dict
def gate(summary: dict) -> list[str]            # ข้อที่ยังไม่ถึงเกณฑ์ ว่างคือผ่าน
```

**ข้อตัดสินใจ**

- `discover_runs` อ่านชื่อโฟลเดอร์ของแต่ละเรื่องจาก registry แล้วหา `<เรื่อง>/04_Work/_lean_runs/*/lean_run_report.json` ที่ `mode` เป็น `production` รอบโหมด experiment ไม่อยู่ในชุดอ้างอิง เพราะตำแหน่งผลของโหมดนั้นไม่ตายตัว โหมดนี้ถูกครอบด้วยเทสต์ที่ย้ายเป้าใน Task 6
- ชุดอ้างอิงอยู่ที่ `<out_root>/reference/<novel_id>/<run_id>/<chapter_id>/` (`chapter.json`, `staged.md`, `engine.log`) สรุปอยู่ที่ `<out_root>/reference/summary.json` พื้นที่จำลองอยู่ที่ `<out_root>/work/` และลบหลังเล่นจบแต่ละรอบ
- `tracked_at="auto"`: เล่นด้วยไฟล์ปัจจุบันก่อน ตอนที่ได้ `prompt_mismatch` ให้เล่นอีกครั้งด้วย commit จาก `commit_before(data_root, run.started_at)` แล้วเก็บผลที่เล่นซ้ำได้ `"worktree"` และ `"run-date"` คือบังคับแบบเดียว
- `summary.json` มี `chapters` (รายการ `to_dict()` ทุกตอน), `replayable_chapters` นับคู่ `(novel_id, chapter_id)` ที่ไม่ซ้ำ, `replayable_novels`, `replayable_quarantined`, `unreplayable_by_reason`
- `gate` คืนข้อความเมื่อ `replayable_chapters < 20`, `replayable_novels < 3` หรือ `replayable_quarantined < 1`
- `crosscheck` เทียบ `staged.md` ของชุดอ้างอิงกับ `<run_dir>/_staged_output/<ตอน>/<ตอน>.md` หลังแทน `\r\n` ด้วย `\n` ทั้งสองฝั่ง และเทียบ `status` กับที่บันทึก เขียน `<out_root>/reference/crosscheck.json` ที่มี `matched`, `differs` (พร้อม `novel_id`, `run_id`, `chapter_id`, `kind` เป็น `staged` หรือ `status`) และ `no_recorded_file` ความต่างเป็นข้อค้นพบ ไม่ทำให้คำสั่งล้ม
- CLI: `python3 -m novel_engine.replay build-reference --data-root <path> [--out <path>] [--tracked-at auto|worktree|run-date] [--novel <id>]...` คืน 0 เมื่อ `gate` ว่าง คืน 3 เมื่อไม่ถึงเกณฑ์, `python3 -m novel_engine.replay crosscheck --data-root <path> [--out <path>]` ค่าเริ่มต้นของ `--out` คือ `<data-root>/04_Work/replay` และ `code_root` คือรากของโค้ดที่กำลังรัน

- [ ] **Step 1: เขียนเทสต์ที่ยังไม่ผ่าน**

```python
# tests/test_replay_reference.py
class ReferenceTests(unittest.TestCase):
    def test_reference_covers_every_recorded_chapter(self):
        summary = build_reference(data_root=fixture.data_root, code_root=ROOT, out_root=out, tracked_at="worktree")
        self.assertEqual(summary["replayable_chapters"], 2)
        self.assertEqual(summary["replayable_quarantined"], 1)
        self.assertTrue((out / "reference" / fixture.novel_id / fixture.run_id / "ch001/staged.md").is_file())

    def test_one_missing_source_does_not_stop_the_other_chapter(self):
        shutil.rmtree(fixture.data_root / fixture.novel_folder / "03_Raw/ch001")
        summary = build_reference(...)
        by_id = {c["chapter_id"]: c for c in summary["chapters"]}
        self.assertFalse(by_id["ch001"]["replayable"])
        self.assertTrue(by_id["ch002"]["replayable"])

    def test_auto_falls_back_to_the_run_date_commit(self):
        # data root เป็น git repo: commit หลังรอบที่บันทึกเปลี่ยน glossary
        summary = build_reference(..., tracked_at="auto")
        self.assertNotEqual({c["chapter_id"]: c for c in summary["chapters"]}["ch001"]["inputs"], "worktree")

    def test_gate_reports_each_unmet_threshold(self):
        self.assertEqual(len(gate({"replayable_chapters": 19, "replayable_novels": 2, "replayable_quarantined": 0})), 3)
        self.assertEqual(gate({"replayable_chapters": 20, "replayable_novels": 3, "replayable_quarantined": 1}), [])

    def test_crosscheck_ignores_line_ending_style_only(self):
        # เขียนไฟล์ที่บันทึกของ ch001 ใหม่ให้ขึ้นบรรทัดแบบ \r\n
        self.assertEqual(crosscheck(data_root=fixture.data_root, out_root=out)["differs"], [])

    def test_crosscheck_reports_a_real_difference(self):
        # ต่อข้อความท้ายไฟล์ที่บันทึกของ ch001
        self.assertEqual(crosscheck(...)["differs"][0]["kind"], "staged")

    def test_experiment_runs_are_not_discovered(self): ...

    def test_build_reference_leaves_the_data_root_untouched_outside_out_root(self): ...
```

- [ ] **Step 2: รันให้เห็นว่าไม่ผ่าน**

Run: `python3 -m unittest tests.test_replay_reference -v`
Expected: ERROR `ModuleNotFoundError: No module named 'novel_engine.replay.runs'`

- [ ] **Step 3: เขียน `runs.py`, `reference.py`, `__main__.py`**

- [ ] **Step 4: รันให้ผ่าน**

Run: `python3 -m unittest tests.test_replay_reference -v`
Expected: `OK` 8 เทสต์

- [ ] **Step 5: Commit**

```bash
git add novel_engine/replay tests
git commit -m "Build and cross-check the replay reference set"
```

- [ ] **Step 6: สร้างชุดอ้างอิงจากข้อมูลจริง**

Run (จาก worktree, `<MAIN>` คือ checkout หลัก): `python3 -m novel_engine.replay build-reference --data-root <MAIN>`
Expected: พิมพ์สรุป และคืน 0

- [ ] **Step 7: ด่านตรวจ**

ถ้าคืน 3: อ่าน `unreplayable_by_reason` ใน `summary.json` ถ้าสาเหตุหลักคือ `engine_error` ให้ตรวจว่าเป็นข้อบกพร่องของตัวเล่นซ้ำหรือไม่ และแก้ด้วยเทสต์ใหม่ ถ้าแก้แล้วยังไม่ถึงเกณฑ์ **หยุดงาน** แล้วรายงานเจ้าของด้วยตัวเลขจาก `summary.json` ห้ามทำ Task 4 ต่อ

- [ ] **Step 8: ตรวจชุดอ้างอิงกับไฟล์ของรอบจริง**

Run: `python3 -m novel_engine.replay crosscheck --data-root <MAIN>`
Expected: คืน 0 จดจำนวน `matched`, `differs`, `no_recorded_file` ไว้ใส่ในรายงานผลของ Task 10

---

### Task 4: ชั้นฐานของแกนใหม่

**Files:**
- Create: `novel_engine/paths.py`, `types.py`, `files.py`, `text_utils.py`, `artifacts.py`, `prompts.py`, `logging.py`, `glossary.py`, `config.py`, `providers/__init__.py`, `providers/base.py`, `providers/trace.py`
- Test: `tests/test_engine_layout.py`, `tests/test_engine_config.py`, `tests/test_engine_providers.py`

**Interfaces:**
- Produces:

```python
# paths.py
CODE_ROOT: Path                                   # โฟลเดอร์ที่มี novel_engine/
def shared_prompts_dir() -> Path                  # CODE_ROOT / "prompts" / "lean" อ่านค่า CODE_ROOT ตอนถูกเรียก
def find_repo_root(novel_root: Path) -> Path
# config.py
class ConfigError(Exception)
def load_app_config(config_path: Path | str = Path(".system/config.yaml")) -> AppConfig
def resolve_provider_command(command, *, novel_root: Path, workspace_root: Path) -> tuple[str, ...]   # เดิมคือ _resolve_provider_command
# glossary.py
def load_glossary_index(glossary_dir) ; def select_non_overlapping_glossary_entries(text, entries)
# providers/base.py: ProviderRunner, ProviderExecutionError, ProviderOutputError, ensure_provider_response, classify_provider_response
# providers/trace.py: write_provider_trace, trace_dir_from_env, context_from_env, extract_system_prompt, redact_secrets
```

`find_repo_root` คืนโฟลเดอร์แรกในลำดับ `novel_root.parent`, `novel_root.parent.parent` ที่มีโฟลเดอร์ `scripts/` ถ้าไม่มีทั้งคู่ คืน `novel_root.parent` `load_app_config` ใช้ค่านี้แทน `workspace_root.parent`

- [ ] **Step 1: เขียนเทสต์ที่ยังไม่ผ่าน**

```python
# tests/test_engine_layout.py
class LayoutTests(unittest.TestCase):
    def test_engine_has_no_legacy_or_windows_code(self):
        for path in (ROOT / "novel_engine").rglob("*.py"):
            if path.relative_to(ROOT).as_posix() == "novel_engine/replay/engines.py":
                continue
            text = path.read_text(encoding="utf-8")
            for token in ("novel_pipeline", "os.name", "RunLedger"):
                self.assertNotIn(token, text, f"{path}: {token}")

    def test_find_repo_root_supports_both_layouts(self):
        (root / "scripts").mkdir()
        (root / "Demo Novel").mkdir(); (root / "novels/demo").mkdir(parents=True)
        self.assertEqual(find_repo_root(root / "Demo Novel"), root)
        self.assertEqual(find_repo_root(root / "novels/demo"), root)

    def test_find_repo_root_falls_back_to_the_parent(self):
        self.assertEqual(find_repo_root(root / "lonely"), root)

# tests/test_engine_config.py
class ConfigTests(unittest.TestCase):
    # ย้ายเป้าจาก test_workspace_routing.py:
    #   test_each_registered_novel_uses_lean_and_its_own_context
    #   test_tdu_fallbacks_stay_on_the_approved_go_models
    #   test_sibling_provider_helper_is_rejected
    #   test_shared_provider_helper_resolves_at_workspace_root
    # ย้ายเป้าจาก test_opencode_provider.py: ทุกเทสต์ที่เรียก novel_pipeline.config (ส่วนที่เรียก preflight ย้ายใน Task 7)
    # ย้ายเป้าจาก "Deep Sea Embers/test_translation.py": เทสต์ของ redact_secrets, write_provider_trace,
    #   ProviderRunner และ classify_provider_response เขียนเป็นคลาส unittest

    def test_new_and_old_loaders_agree_for_every_registered_novel(self):
        for relative in CONFIGS:
            self.assertEqual(new_config.load_app_config(ROOT / relative).to_dict(),
                             old_config.load_app_config(ROOT / relative).to_dict(), relative)

    def test_novel_under_novels_folder_resolves_shared_helper(self):
        # <tmp>/scripts/opencode_provider_shim.py + <tmp>/novels/ohk/.system (คัดลอกจาก One Hit Kill Swordmaster)
        config = load_app_config(tmp / "novels/ohk/.system/config.yaml")
        helper = [t for spec in config.providers.values() for t in spec.executable if t.endswith("opencode_provider_shim.py")]
        self.assertTrue(helper and all(Path(t).is_relative_to(tmp / "scripts") for t in helper))

    def test_backslash_helper_path_is_still_accepted(self):
        resolved = resolve_provider_command(("python3", "scripts\\opencode_provider_shim.py"),
                                            novel_root=tmp / "Demo Novel", workspace_root=tmp)
        self.assertEqual(resolved[1], str((tmp / "scripts/opencode_provider_shim.py").resolve()))

# tests/test_engine_providers.py
class ProviderTests(unittest.TestCase):
    def test_new_and_old_build_the_same_command(self):
        # สำหรับ ProviderSpec แบบ argv และแบบ stdin: new_runner.build_command(request) == old_runner.build_command(request)

    def test_new_and_old_classify_responses_the_same(self):
        # stdout ว่าง, returncode 1, returncode 124, stdout ปกติ

    def test_run_writes_a_v1_trace_record(self):
        # executable = (sys.executable, "-c", "import sys; print(sys.stdin.read().upper())"), prompt_transport="stdin"
        self.assertEqual(event["schema"], "novel.provider-trace.v1")
        self.assertEqual(event["request"]["user_prompt_sha256"], hashlib.sha256(b"hello").hexdigest())
        self.assertEqual(event["response"]["stdout"].strip(), "HELLO")

    def test_retry_follows_the_configured_failure_kinds(self):
        # แทน run ด้วยลำดับคำตอบ [ล้ม, สำเร็จ] และ time.sleep ด้วยฟังก์ชันว่าง: เรียก 2 ครั้ง ได้คำตอบที่สอง
```

- [ ] **Step 2: รันให้เห็นว่าไม่ผ่าน**

Run: `python3 -m unittest tests.test_engine_layout tests.test_engine_config tests.test_engine_providers -v`
Expected: ERROR `ModuleNotFoundError: No module named 'novel_engine.paths'`

- [ ] **Step 3: ยกโค้ดตามตารางโครงไฟล์และกฎการยกโค้ด เขียน `paths.py` ใหม่**

- [ ] **Step 4: รันให้ผ่าน**

Run: `python3 -m unittest tests.test_engine_layout tests.test_engine_config tests.test_engine_providers -v`
Expected: `OK`

- [ ] **Step 5: Commit**

```bash
git add novel_engine tests
git commit -m "Port config, providers and shared utilities into novel_engine"
```

---

### Task 5: ขั้นแปล ต้นฉบับ ชื่อตอน และกฎเฉพาะเรื่อง

**Files:**
- Create: `novel_engine/stages/__init__.py`, `stages/helpers.py`, `stages/translate.py`, `stages/refine.py`, `stages/qa.py`, `stages/format.py`, `novel_engine/source.py`, `checks.py`, `titles.py`, `novel_rules.py`
- Test: `tests/test_engine_stages.py`, `tests/test_engine_equivalence.py`

**Interfaces:**
- Consumes: ทุกอย่างจาก Task 4
- Produces (ชื่อเดิมใน `novel_pipeline/pipeline.py` หรือ `lean.py` อยู่ในวงเล็บ):

| ไฟล์ | ชื่อ |
| --- | --- |
| `source.py` | `load_chapter_source_and_blocks(config, chapter_id) -> tuple[ChapterSource, list[TextBlock]]` (`_load_chapter_source_and_blocks`) |
| `checks.py` | `apply_source_script_annotation_repairs(text) -> tuple[str, list[dict[str, str]]]` (`_apply_source_script_annotation_repairs`), `validate_formatted_text(text, source_text=None) -> list[str]` |
| `titles.py` | `resolve_chapter_output_title(config, chapter_id, chapter_source) -> str` (`_resolve_chapter_output_title`) พร้อมฟังก์ชันช่วยที่มันเรียก |
| `novel_rules.py` | `HGD_TITLE_MAP`, `HGD_TITLE_RE`, `normalize_hgd_chapter_title`, `looks_like_hgd_english_title`, `looks_like_irs_english_title`, `write_hgd_title_sidecar`, `apply_tdu_repairs` (`_apply_tdu_repairs` ของ `lean.py`) |
| `stages/*.py` | `run_literal_translation_stage`, `run_refine_stage`, `run_qa_stage`, `split_long_paragraphs` (`_split_long_paragraphs`), `format_glossary_subset` |

ทุกบรรทัดที่เทียบ `novel_id` กับชื่อเรื่องต้องอยู่ใน `novel_rules.py` เท่านั้น `titles.py` เรียกผ่านฟังก์ชันของไฟล์นั้น เพื่อให้ส่วนที่ 4 รู้ว่าต้องย้ายอะไร

- [ ] **Step 1: เขียนเทสต์ที่ยังไม่ผ่าน**

```python
# tests/test_engine_equivalence.py  (ลบใน PR ที่ 2 พร้อมเครื่องเดิม)
class EquivalenceTests(unittest.TestCase):
    def test_titles_match_the_old_engine(self):
        cases = [  # (novel_id, source_language, chapter_id, source_title, sidecar thai_title หรือ None)
            ("one-hit-kill-swordmaster", "en", "ch001", "Chapter 1: Taking Risks", "บทที่ 1: การเสี่ยง"),
            ("one-hit-kill-swordmaster", "en", "ch002", "Chapter 2: No Sidecar", None),
            ("horror-game-developer", "en", "ch001", <ชื่อแรกใน HGD_TITLE_MAP ในรูป "Chapter 1 - ...">, None),
            ("horror-game-developer", "en", "ch002", "Chapter 2 - Not In The Map", None),
            ("infinite-regressor-stories", "en", "ch003", "Chapter 3 - Something", None),
            ("deep-sea-embers", "zh", "ch004", "第四章 名字", None),
            ("deep-sea-embers", "zh", "ch005", "第五章", None),
            ("deep-sea-embers", "zh", "ch006", "", None),
        ]
        for case in cases:
            self.assertEqual(outcome(new_titles.resolve_chapter_output_title, case),
                             outcome(old_pipeline._resolve_chapter_output_title, case))
        # outcome คืน ("ok", ค่า) หรือ ("error", ชนิด, ข้อความ) และสร้าง workspace ชั่วคราวใหม่ทุกครั้ง

    def test_format_checks_match_the_old_engine(self):
        for text, source in [("ปกติ", None), ("มี 漢 ปน", None), ('"\nบรรทัด', None), ("provider quota", None),
                             ("ก ข", "ก  ข"), ("ก ข ค", "ก ข")]:
            self.assertEqual(new_checks.validate_formatted_text(text, source), old_pipeline.validate_formatted_text(text, source))

    def test_annotation_repairs_match_the_old_engine(self):
        for text in ["คำ [漢字] ต่อ", "คำ（漢字）ต่อ", "คำ《書名》ต่อ", "ไม่มีอะไร", "คำ [English] ต่อ"]: ...

    def test_blocks_match_the_old_engine(self):
        # ต้นฉบับจีนยาว 3,000 อักษร และอังกฤษยาว 1,500 คำที่เขียนขึ้นเอง ผ่าน load_chapter_source_and_blocks ทั้งสองเครื่อง
        self.assertEqual([vars(b) for b in new_blocks], [vars(b) for b in old_blocks])

    def test_tdu_repairs_match_the_old_engine(self): ...

# tests/test_engine_stages.py
# ย้ายเป้าจาก test_workspace_routing.py:
#   test_refinement_cleaner_preserves_story_lists_and_scene_tail
#   test_lean_repair_removes_cjk_source_annotations_before_qa
#   test_tdu_repair_normalizes_observed_names_and_typos
# ย้ายเป้าจาก "Deep Sea Embers/test_translation.py": เทสต์ของ format_glossary_subset, parse_literal_pairs,
#   _clean_refined_output, split_blocks และ _split_long_paragraphs เขียนเป็นคลาส unittest
```

- [ ] **Step 2: รันให้เห็นว่าไม่ผ่าน**

Run: `python3 -m unittest tests.test_engine_equivalence tests.test_engine_stages -v`
Expected: ERROR `ModuleNotFoundError: No module named 'novel_engine.titles'`

- [ ] **Step 3: ยกโค้ดตามตาราง**

- [ ] **Step 4: รันให้ผ่าน**

Run: `python3 -m unittest tests.test_engine_equivalence tests.test_engine_stages tests.test_engine_layout -v`
Expected: `OK`

- [ ] **Step 5: Commit**

```bash
git add novel_engine tests
git commit -m "Port translation stages, titles and novel rules into novel_engine"
```

---

### Task 6: สายแปลของ Lean

**Files:**
- Create: `novel_engine/run/__init__.py`, `run/checkpoints.py`, `run/routes.py`, `run/glossary_terms.py`, `run/chapter.py`, `run/gate.py`, `run/batch.py`
- Test: `tests/test_engine_run.py` และเพิ่มใน `tests/test_engine_equivalence.py`

**Interfaces:**
- Consumes: ทุกอย่างจาก Task 4 และ 5
- Produces (แบ่ง `novel_pipeline/lean.py` ตามฟังก์ชัน ไม่แก้เนื้อใน):

| ไฟล์ | ฟังก์ชันจาก `lean.py` (ชื่อใหม่เมื่อเปลี่ยน) |
| --- | --- |
| `run/checkpoints.py` | `_utc_now` → `utc_now`, `_digest` → `digest`, `_file_digest`, `_pipeline_prompt_digest` → `pipeline_prompt_digest`, `_glossary_digest` → `glossary_digest`, `_checkpoint_input_hash` → `checkpoint_input_hash`, `_read_matching_checkpoint` → `read_matching_checkpoint`, `_literal_from_dict` → `literal_from_dict`, `_refined_from_dict` → `refined_from_dict`, `_qa_from_dict` → `qa_from_dict` |
| `run/routes.py` | `_context` → `set_trace_context`, `_run_literal_with_configured_fallbacks` → `run_literal`, `_run_refinement_with_configured_fallbacks` → `run_refinement`, `_run_qa_with_configured_fallbacks` → `run_qa`, `_has_verbatim_adjudication_evidence` |
| `run/glossary_terms.py` | `_chapter_glossary_subset` → `chapter_glossary_subset`, `_source_term_pattern`, `project_glossary_terms`, `_harvest_candidates` → `harvest_candidates`, `_review_proposed_candidates` → `review_proposed_candidates`, `_promote_reviewed_candidates` → `promote_reviewed_candidates` |
| `run/chapter.py` | `ChapterQualityError`, `_repair_refined_source_annotations`, `_split_lean_long_paragraphs` → `split_lean_long_paragraphs`, `_assemble_chapter_markdown` → `assemble_chapter_markdown`, `run_chapter` |
| `run/gate.py` | `_trace_metrics` → `trace_metrics`, `_run_production_sentinel` → `run_production_sentinel`, `_promote_staged_outputs` → `promote_staged_outputs` |
| `run/batch.py` | `_parse_chapters` → `parse_chapters`, `main(argv: list[str] | None = None) -> int` |

`run/batch.py` ต้อง import `load_app_config`, `run_chapter`, `run_production_sentinel`, `promote_staged_outputs` เข้ามาในชื่อของตัวเอง เพราะเทสต์แทนค่าที่ `novel_engine.run.batch.<ชื่อ>` ตัวเลือกบรรทัดคำสั่ง ข้อความ และรูปของรายงานใน `main` ต้องเหมือน `lean.main` ทุกตัวอักษร

- [ ] **Step 1: เขียนเทสต์ที่ยังไม่ผ่าน**

```python
# tests/test_engine_run.py — ย้ายเป้าจาก test_workspace_routing.py ทุกเทสต์ต่อไปนี้ โดยคงข้อยืนยันเดิมทุกข้อ:
#   test_lean_assembly_removes_only_exact_leading_title_line_after_qa
#   test_lean_assembly_preserves_unknown_inline_and_later_title_like_story_text
#   test_real_lean_keeps_source_heading_for_qa_but_not_duplicate_reader_heading
#   test_real_lean_stages_use_shared_prompts_and_local_formatter
#   test_staged_sentinel_ignores_old_product_and_other_novels
#   test_literal_and_harvest_use_configured_fallback_routes
#   test_partial_promotion_is_reported_when_later_disk_write_fails
#   test_production_promotes_only_after_sentinel_passes
#   test_production_quarantines_sentinel_block_without_overwriting_output
#   test_production_continues_after_chapter_failure
#   test_production_rejects_paths_outside_selected_novel_before_provider_calls (ส่วนที่เรียก lean.main)
# ย้ายเป้าจาก test_semantic_detection.py: ทุกเทสต์ที่ใช้ novel_pipeline.lean
# ย้ายเป้าจาก test_lean_formatting.py: ทุกเทสต์
# จุดแทนค่า: lean.ProviderRunner → novel_engine.providers.base.ProviderRunner,
#   lean.load_app_config / run_chapter → novel_engine.run.batch.<ชื่อเดิม>,
#   lean._run_production_sentinel → novel_engine.run.batch.run_production_sentinel

class ExperimentModeTests(unittest.TestCase):
    def test_experiment_mode_writes_the_same_report_as_the_old_engine(self):
        # workspace ชั่วคราวเดียวกันสองชุด ตัวตอบตามบทชุดเดียวกัน รัน old lean.main และ new batch.main
        # ด้วย --mode experiment --output-dir <work>/exp --trace-dir <work>/exp/trace
        self.assertEqual(strip(new_report), strip(old_report))   # strip ตัด started_at, finished_at, เส้นทาง, metrics.provider_seconds
        self.assertEqual(new_md.read_bytes(), old_md.read_bytes())

# เพิ่มใน tests/test_engine_equivalence.py
    def test_glossary_projection_matches_the_old_engine(self):
        # รายการคำ 3 คำ (คำหนึ่งเป็นส่วนของอีกคำ) กับข้อความต้นฉบับ 4 แบบ
    def test_checkpoint_hashes_match_the_old_engine(self):
        self.assertEqual(new_cp.checkpoint_input_hash(stage="refinement", source_hash="a", glossary_hash="b", prompt_hash="c", dependencies={"x": "y"}),
                         old_lean._checkpoint_input_hash(stage="refinement", source_hash="a", glossary_hash="b", prompt_hash="c", dependencies={"x": "y"}))
    def test_long_paragraph_split_matches_the_old_engine(self): ...
```

- [ ] **Step 2: รันให้เห็นว่าไม่ผ่าน**

Run: `python3 -m unittest tests.test_engine_run -v`
Expected: ERROR `ModuleNotFoundError: No module named 'novel_engine.run'`

- [ ] **Step 3: ยกโค้ดตามตาราง**

- [ ] **Step 4: รันให้ผ่าน**

Run: `python3 -m unittest tests.test_engine_run tests.test_engine_equivalence tests.test_engine_layout -v`
Expected: `OK`

- [ ] **Step 5: เล่นซ้ำตัวอย่างสังเคราะห์ด้วยแกนใหม่**

เพิ่มใน `tests/test_replay_chapter.py`:

```python
class NewEngineReplayTests(unittest.TestCase):
    def test_new_engine_matches_the_old_engine_on_the_synthetic_run(self):
        fixture = build_recorded_fixture(tmp / "data", load_engine("novel_pipeline"))
        for chapter_id in fixture.chapter_ids:
            old = replay(load_engine("novel_pipeline"), chapter_id).to_dict()
            new = replay(load_engine("novel_engine"), chapter_id).to_dict()
            for key in ("replayable", "status", "error", "sentinel_counts", "served", "staged_sha256"):
                self.assertEqual(new[key], old[key], f"{chapter_id}: {key}")
```

Run: `python3 -m unittest tests.test_replay_chapter -v`
Expected: `OK` 10 เทสต์ เทสต์นี้คือตัวอย่างเล่นซ้ำขนาดเล็กที่ CI รัน

- [ ] **Step 6: Commit**

```bash
git add novel_engine tests
git commit -m "Port the Lean run into novel_engine"
```

---

### Task 7: ดึงต้นฉบับ ตรวจก่อนรัน และตั้งเรื่องใหม่

**Files:**
- Create: `novel_engine/fetch.py`, `novel_engine/adapters/` (ทุกไฟล์ใน `novel_pipeline/adapters/`), `novel_engine/preflight.py`, `novel_engine/project_setup.py`, `novel_engine/templates/prompts/`, `novel_engine/templates/00_Templates/`, `docs/superpowers/plans/2026-12-30-init-novel-template-differences.md`
- Modify: `pyproject.toml` (เพิ่ม `[tool.setuptools.package-data]` ด้วย `novel_engine = ["templates/**/*"]`)
- Test: `tests/test_engine_adapters.py`, `tests/test_engine_setup.py`

**Interfaces:**
- Produces: `fetch.load_or_build_manifest`, `fetch.resolve_chapter_meta`, `fetch.run_fetch_stage`, `adapters.get_adapter(source_config)`, `preflight.build_preflight_summary(config) -> dict`, `preflight.print_preflight_summary(summary)`, `project_setup.initialize_novel_project(...)` ลายเซ็นเดิมทุกตัว

**ข้อตัดสินใจ**

- แม่แบบชุดเดียวคัดลอกจากเรื่องสุดท้ายใน `00_Config/novel_registry.json` ของ `main` ที่ Git ติดตามทั้ง `prompts/` และ `00_Templates/` คาดว่าเป็น `A Gacha Addicts Fusionpunk Life` ให้ยืนยันด้วย `git ls-files`
- `initialize_novel_project` คัดลอก `prompts/` และ `00_Templates/` จาก `novel_engine/templates/` แทนเรื่องที่ `--config` ชี้ ส่วน `providers.yaml`, `style_profiles.yaml` และค่าตั้งต้นอื่นยังมาจากเรื่องที่ `--config` ชี้ตามเดิม
- เอกสารความต่างมีตารางหนึ่งแถวต่อไฟล์แม่แบบ บอกว่าชุดของแต่ละเรื่องเหมือนต้นแบบ ต่างจากต้นแบบ (จำนวนบรรทัดที่ต่าง) หรือไม่มีไฟล์นั้น และรายการไฟล์ที่มีเฉพาะบางเรื่อง

- [ ] **Step 1: เขียนเทสต์ที่ยังไม่ผ่าน**

```python
# tests/test_engine_adapters.py — ย้ายเป้าทุกเทสต์จาก test_toonnovel_adapter.py, test_wetriedtls_adapter.py,
#   test_xszj_adapter.py, "Deep Sea Embers/test_fanfiction_jina_adapter.py" และเทสต์ตัวเชื่อมเว็บใน
#   "Deep Sea Embers/test_translation.py" ทุกเทสต์ต้องใช้หน้าเว็บตัวอย่างในเทสต์เอง ห้ามต่อเครือข่าย
    def test_every_old_adapter_name_is_registered(self):
        self.assertEqual(sorted(new_adapters._ADAPTER_REGISTRY), sorted(old_adapters._ADAPTER_REGISTRY))

# tests/test_engine_setup.py — ย้ายเป้าจาก test_source_state_readiness.py ทุกเทสต์,
#   จาก test_opencode_provider.py เทสต์ที่เรียก build_preflight_summary, และจาก test_workspace_routing.py:
#   test_new_novel_setup_selects_lean_without_inheriting_voice
#   test_new_novel_setup_never_inherits_template_fetch_adapter
#   test_new_novel_setup_records_explicit_adapter
    def test_new_novel_gets_the_engine_templates(self):
        result = initialize_novel_project(template_config=load_app_config(ROOT / "Deep Sea Embers/.system/config.yaml"),
                                          project_root=tmp / "new", title="Demo", source_url="https://example.invalid/toc")
        self.assertEqual(tree_digest(tmp / "new/prompts"), tree_digest(ROOT / "novel_engine/templates/prompts"))
        self.assertEqual(tree_digest(tmp / "new/00_Templates"), tree_digest(ROOT / "novel_engine/templates/00_Templates"))

    def test_preflight_summary_matches_the_old_engine(self):
        for relative in CONFIGS[:2]:
            self.assertEqual(new_preflight.build_preflight_summary(new_load(ROOT / relative)),
                             old_preflight.build_preflight_summary(old_load(ROOT / relative)))
```

- [ ] **Step 2: รันให้เห็นว่าไม่ผ่าน**

Run: `python3 -m unittest tests.test_engine_adapters tests.test_engine_setup -v`
Expected: ERROR `ModuleNotFoundError: No module named 'novel_engine.adapters'`

- [ ] **Step 3: ยกโค้ด คัดลอกแม่แบบ และเขียนเอกสารความต่าง**

- [ ] **Step 4: รันให้ผ่าน**

Run: `python3 -m unittest tests.test_engine_adapters tests.test_engine_setup tests.test_engine_layout -v`
Expected: `OK`

- [ ] **Step 5: Commit**

```bash
git add pyproject.toml novel_engine tests docs/superpowers/plans/2026-12-30-init-novel-template-differences.md
git commit -m "Port fetch, preflight and novel setup into novel_engine"
```

---

### Task 8: เครื่องมือแปลชื่อตอน

**Files:**
- Create: `novel_engine/title_tool.py`
- Test: `tests/test_engine_title_tool.py`

**Interfaces:**
- Consumes: `load_app_config`, `PromptStore`, `ProviderRunner`, `ensure_provider_response`, `load_glossary_index`, `select_non_overlapping_glossary_entries`, `format_glossary_subset`, `chapter_dir`, `parse_chapter_range`, `validate_text_script`
- Produces: `translate_chapter_titles(*, config: AppConfig, chapter_ids: list[str], run_id: str = "") -> None` ยกจาก `Deep Sea Embers/scripts/translate_chapter_titles.py` ทั้งไฟล์ ยกเว้น `main` ไฟล์เดิมยังไม่ลบใน PR นี้ prompt ชื่อตอนยังอ่านจาก `config.workspace.prompts` ของเรื่องนั้น

- [ ] **Step 1: เขียนเทสต์ที่ยังไม่ผ่าน**

```python
# tests/test_engine_title_tool.py
class TitleToolTests(unittest.TestCase):
    def test_new_tool_matches_the_old_script(self):
        # โหลดสคริปต์เดิมด้วย importlib จากเส้นทางไฟล์ สร้าง workspace ชั่วคราวสองชุดที่เหมือนกัน:
        # .system และ prompts ของ Deep Sea Embers, ต้นฉบับ 3 ตอนที่ชื่อเขียนขึ้นเอง, glossary 1 คำที่อยู่ในชื่อ ch002
        # แทน ProviderRunner.run_with_retry ของแต่ละเครื่องด้วยตัวตอบเดียวกันที่เก็บ request.prompt
        self.assertEqual(new_prompts, old_prompts)
        for chapter_id in ("ch001", "ch002", "ch003"):
            self.assertEqual(read_title(new_ws, chapter_id), read_title(old_ws, chapter_id))

    def test_answer_that_drops_an_approved_term_fails_the_same_way(self):
        self.assertEqual(outcome(new_tool), outcome(old_tool))   # ("error", ชนิด, ข้อความ) เหมือนกัน
```

- [ ] **Step 2: รันให้เห็นว่าไม่ผ่าน**

Run: `python3 -m unittest tests.test_engine_title_tool -v`
Expected: ERROR `ModuleNotFoundError: No module named 'novel_engine.title_tool'`

- [ ] **Step 3: ยกโค้ด**

- [ ] **Step 4: รันให้ผ่าน**

Run: `python3 -m unittest tests.test_engine_title_tool tests.test_engine_layout -v`
Expected: `OK`

- [ ] **Step 5: Commit**

```bash
git add novel_engine/title_tool.py tests/test_engine_title_tool.py
git commit -m "Move the chapter-title tool into novel_engine"
```

---

### Task 9: คำสั่ง 7 คำสั่ง

**Files:**
- Create: `novel_engine/cli.py`, `novel_engine/__main__.py`
- Test: `tests/test_engine_cli.py`

**Interfaces:**
- Consumes: `run.batch.main`, `load_app_config`, `configure_logging`, `build_preflight_summary`, `print_preflight_summary`, `initialize_novel_project`, `get_adapter`, ฟังก์ชันของ `fetch.py`, `translate_chapter_titles`, `parse_chapter_range`
- Produces: `build_parser() -> argparse.ArgumentParser`, `main(argv: list[str] | None = None) -> int`

**ข้อตัดสินใจ**

- คำสั่ง: `run`, `lean-run`, `resume`, `status`, `preflight`, `init-novel`, `fetch`, `translate-titles` คำสั่งอื่นของเครื่องเดิมไม่มี
- ตัวเลือกทั่วไป (`--config`, `--novel`, `--run-id`, `--force`) และตัวเลือกของ 6 คำสั่งแรกกับ `lean-run` คัดลอกจาก `novel_pipeline/cli.py` ทุกตัว รวมตัวเลือกที่ Lean ปฏิเสธ เพื่อให้ข้อความปฏิเสธเหมือนเดิม
- ตัวจัดการคัดลอกเฉพาะสาขา Lean ของ `cmd_run`, `cmd_resume`, `cmd_status` และทั้งฟังก์ชันของ `cmd_preflight`, `cmd_init_novel`, `cmd_fetch`, `cmd_lean_run`
- `translate-titles` รับ `--range` (บังคับ) และ `--run-id` แล้วเรียก `translate_chapter_titles(config=config, chapter_ids=parse_chapter_range(args.chapter_range), run_id=args.run_id or "")` คืน 0
- การตั้งค่าที่ `pipeline_engine` ไม่ใช่ `lean` พิมพ์ `[ERROR] The workspace CLI supports Lean configs only.` ทาง stderr และคืน 1 (ตัดประโยคที่พูดถึงเครื่องเก่าออก)

- [ ] **Step 1: เขียนเทสต์ที่ยังไม่ผ่าน**

```python
# tests/test_engine_cli.py
CONFIG = str(ROOT / "One Hit Kill Swordmaster/.system/config.yaml")

class CliTests(unittest.TestCase):
    def test_run_commands_forward_the_same_arguments_as_the_old_cli(self):
        cases = [
            ["--config", CONFIG, "--run-id", "r1", "run", "--range", "ch001-ch002"],
            ["--config", CONFIG, "run", "--run-id", "r1", "--chapter-id", "ch003"],
            ["--config", CONFIG, "run", "--range", "ch001"],                          # ไม่มี run id
            ["--config", CONFIG, "run", "--run-id", "r1", "--range", "ch001", "--force"],
            ["--config", CONFIG, "run", "--run-id", "r1", "--range", "ch001", "--style-profile", "x"],
            ["--config", CONFIG, "run", "--run-id", "r1", "--text", "abc"],
            ["--config", CONFIG, "lean-run", "--chapters", "ch001", "--run-id", "r1", "--resume", "--dry-run"],
            ["--config", CONFIG, "--novel", "wrong-id", "status"],
            ["run"],                                                                    # ไม่มี --config
        ]
        for argv in cases:
            self.assertEqual(run_new(argv), run_old(argv), argv)
        # run_old แทน novel_pipeline.lean.main, run_new แทน novel_engine.run.batch.main ด้วยตัวเก็บ argv ที่คืน 0
        # ทั้งคู่คืน (exit code, argv ที่ส่งต่อหรือ None, stderr)

    def test_status_and_resume_match_the_old_cli(self):
        # config ที่ workspace ชี้ไปโฟลเดอร์ชั่วคราวซึ่งมี _lean_runs/r1/lean_run_report.json (chapters_requested "ch001-ch002")
        for argv in (["status"], ["--run-id", "r1", "status"], ["--run-id", "missing", "status"],
                     ["--run-id", "r1", "resume"], ["resume"], ["--run-id", "r1", "resume", "--until-chapter", "ch001"]):
            self.assertEqual(run_new(argv), run_old(argv), argv)    # เทียบ stdout ด้วย

    def test_removed_commands_are_rejected_by_the_parser(self):
        for command in ("report", "inspect-block", "rerun-block", "scan-terms", "approve-terms",
                        "translate-literal", "refine", "qa", "format"):
            with self.assertRaises(SystemExit) as caught, contextlib.redirect_stderr(io.StringIO()):
                cli.main(["--config", CONFIG, command])
            self.assertEqual(caught.exception.code, 2)

    def test_non_lean_config_is_rejected(self): ...        # ย้ายเป้าจาก test_workspace_cli_rejects_legacy_engine

    def test_translate_titles_passes_the_parsed_range(self):
        with patch.object(cli, "translate_chapter_titles") as tool:
            self.assertEqual(cli.main(["--config", CONFIG, "translate-titles", "--range", "ch001-ch003", "--run-id", "t1"]), 0)
        self.assertEqual(tool.call_args.kwargs["chapter_ids"], ["ch001", "ch002", "ch003"])
        self.assertEqual(tool.call_args.kwargs["run_id"], "t1")

    def test_module_entry_point_runs(self):
        done = subprocess.run([sys.executable, "-m", "novel_engine", "--help"], cwd=ROOT, capture_output=True, text=True)
        self.assertEqual(done.returncode, 0)
        for command in ("run", "lean-run", "resume", "status", "preflight", "init-novel", "fetch", "translate-titles"):
            self.assertIn(command, done.stdout)
```

- [ ] **Step 2: รันให้เห็นว่าไม่ผ่าน**

Run: `python3 -m unittest tests.test_engine_cli -v`
Expected: ERROR `ModuleNotFoundError: No module named 'novel_engine.cli'`

- [ ] **Step 3: เขียน `cli.py` และ `__main__.py`**

- [ ] **Step 4: รันให้ผ่าน**

Run: `python3 -m unittest tests.test_engine_cli tests.test_engine_layout -v`
Expected: `OK`

- [ ] **Step 5: เพิ่มเทสต์ของที่ไม่ถูกใช้ใน `tests/test_engine_layout.py`**

```python
    def test_no_unreferenced_top_level_names(self):
        # ใช้ ast เก็บชื่อฟังก์ชันและคลาสระดับบนสุดทุกไฟล์ใน novel_engine/ (ยกเว้น replay/)
        # ชื่อที่ปรากฏเป็นคำเต็มใน novel_engine/ และ tests/ รวมกันเพียงครั้งเดียว ถือว่าไม่ถูกใช้
        self.assertEqual(unreferenced - {"main", "_run_provider_process", "redact_secrets"}, set())
```

Run: `python3 -m unittest tests.test_engine_layout -v`
Expected: FAIL พร้อมรายชื่อที่ไม่ถูกใช้

- [ ] **Step 6: ลบชื่อที่เทสต์รายงาน ทำซ้ำจนผ่าน แล้วรันเทสต์ทั้งชุด**

Run: `python3 -m unittest discover -s tests -t . -b`
Expected: `OK`

- [ ] **Step 7: Commit**

```bash
git add novel_engine tests
git commit -m "Add the seven-command CLI and drop unused code from novel_engine"
```

---

### Task 10: เทียบแกนใหม่กับชุดอ้างอิง และส่ง PR

**Files:**
- Create: `novel_engine/replay/compare.py`, `docs/superpowers/plans/2026-12-30-novel-engine-replay-results.md`
- Modify: `novel_engine/replay/__main__.py` (เพิ่มคำสั่ง `compare`)
- Test: `tests/test_replay_compare.py`

**Interfaces:**
- Consumes: ชุดอ้างอิงของ Task 3, `load_engine`, `build_sandbox`, `replay_chapter`
- Produces:

```python
COMPARED_KEYS = ("served", "staged_sha256", "status", "error", "sentinel_counts")
def compare_candidate(*, data_root: Path, code_root: Path, out_root: Path, engine_name: str = "novel_engine") -> dict
```

`compare_candidate` เล่นซ้ำทุกตอนที่ `replayable` เป็นจริงในชุดอ้างอิง ด้วย `inputs` เดียวกับที่ชุดอ้างอิงบันทึก (`"worktree"` คือ `tracked_at=None`) เก็บผลที่ `<out_root>/candidate/` รูปเดียวกับชุดอ้างอิง คืนและเขียน `<out_root>/candidate/summary.json` ที่มี `compared`, `matched`, `mismatches` (พร้อม `novel_id`, `run_id`, `chapter_id` และ `keys` ที่ต่าง) CLI `python3 -m novel_engine.replay compare --data-root <path> [--out <path>] [--engine novel_engine]` คืน 0 เมื่อ `mismatches` ว่างและ `compared` มากกว่า 0 คืน 4 เมื่อมีความต่าง

- [ ] **Step 1: เขียนเทสต์ที่ยังไม่ผ่าน**

```python
# tests/test_replay_compare.py
class CompareTests(unittest.TestCase):
    def setUp(self):
        self.fixture = build_recorded_fixture(self.tmp / "data", load_engine("novel_pipeline"))
        build_reference(data_root=self.fixture.data_root, code_root=ROOT, out_root=self.out, tracked_at="worktree")

    def test_new_engine_matches_the_reference(self):
        summary = compare_candidate(data_root=self.fixture.data_root, code_root=ROOT, out_root=self.out)
        self.assertEqual((summary["compared"], summary["matched"], summary["mismatches"]), (2, 2, []))

    def test_a_one_character_output_change_is_reported(self):
        original = chapter.assemble_chapter_markdown
        with patch.object(chapter, "assemble_chapter_markdown", lambda *a, **k: original(*a, **k) + " "):
            summary = compare_candidate(...)
        self.assertEqual(summary["mismatches"][0]["keys"], ["staged_sha256"])

    def test_a_changed_prompt_is_reported_as_a_mismatch_not_skipped(self):
        # แทน run.routes.set_trace_context ไม่ได้เปลี่ยน prompt จึงแทน PromptStore.render ของแกนใหม่ให้ต่อช่องว่างท้ายข้อความ
        self.assertIn("served", summary["mismatches"][0]["keys"])

    def test_empty_reference_fails(self):
        self.assertEqual(main(["compare", "--data-root", str(empty_root), "--out", str(empty_out)]), 4)
```

- [ ] **Step 2: รันให้เห็นว่าไม่ผ่าน**

Run: `python3 -m unittest tests.test_replay_compare -v`
Expected: ERROR `ModuleNotFoundError: No module named 'novel_engine.replay.compare'`

- [ ] **Step 3: เขียน `compare.py` และเพิ่มคำสั่ง `compare`**

- [ ] **Step 4: รันให้ผ่าน**

Run: `python3 -m unittest tests.test_replay_compare -v`
Expected: `OK` 4 เทสต์

- [ ] **Step 5: เทียบกับข้อมูลจริง**

Run: `python3 -m novel_engine.replay compare --data-root <MAIN>`
Expected: คืน 0 และ `matched` เท่ากับ `compared` ถ้าคืน 4 ให้ใช้ superpowers:systematic-debugging กับตอนแรกใน `mismatches` แก้ที่แกนใหม่พร้อมเทสต์ที่จับกรณีนั้น แล้วรันใหม่ ห้ามแก้ชุดอ้างอิงและห้ามแก้เครื่องเดิม

- [ ] **Step 6: รันตัวตรวจรวม**

Run: `python3 scripts/verify.py`
Expected: ผ่านทุกขั้น รวมเทสต์เดิมของเครื่องเดิมที่ไม่ได้แก้

- [ ] **Step 7: เขียนรายงานผล**

`docs/superpowers/plans/2026-12-30-novel-engine-replay-results.md` มีเฉพาะตัวเลขและรหัส ห้ามมีเนื้อหานิยาย: จำนวนรอบและตอนที่พบ, จำนวนตอนที่เล่นซ้ำได้แยกตามเรื่องและตามที่มาของไฟล์ (`worktree` หรือ commit), จำนวนตอนที่เล่นซ้ำไม่ได้แยกตามเหตุผล, ผล `crosscheck` (`matched`, `differs`, `no_recorded_file`), ผล `compare` (`compared`, `matched`), จำนวนบรรทัดของ `novel_engine/` เทียบกับ `novel_pipeline/`, และข้อจำกัด: รอบโหมด experiment ไม่อยู่ในชุดอ้างอิง

- [ ] **Step 8: Commit**

```bash
git add novel_engine/replay tests docs/superpowers/plans/2026-12-30-novel-engine-replay-results.md
git commit -m "Compare novel_engine against the replay reference set"
```

- [ ] **Step 9: ขอคำสั่งจากเจ้าของก่อน push**

รายงานเจ้าของด้วยตัวเลขจากรายงานผล และแจ้งว่าการ push อาจทำให้ Vercel สร้างหน้าตัวอย่าง เมื่อเจ้าของสั่ง จึง push branch และเปิด PR เข้า `main` เนื้อหา PR มีลิงก์เอกสารออกแบบ รายงานผล และเอกสารความต่างของแม่แบบ ห้าม merge เอง

## สิ่งที่แผนนี้ไม่ทำ

- ไม่ย้ายเป้า `test_workspace_health.py`, `test_verify.py` และเทสต์ใน `scripts/` เพราะทดสอบสคริปต์ที่ยังผูกกับเครื่องเดิมจนถึง PR ที่ 2
- ไม่ย้ายเทสต์ใน `Deep Sea Embers/test_translation.py` ที่ทดสอบของที่ไม่ยกมา (ledger, การสแกนคำศัพท์, การซ่อมของเครื่องเดิม)

- ไม่สลับคำสั่ง `novel-pipeline` ไม่ลบ `novel_pipeline/` ไม่ลบเทสต์เดิม และไม่แก้คู่มือ ทั้งหมดอยู่ใน PR ที่ 2
- ไม่ย้ายกฎเฉพาะเรื่องออกจากโค้ด อยู่ใน PR ที่ 5
- ไม่แก้สกิลของเจ้าของที่อยู่นอก repo ทำหลัง PR ที่ 2
