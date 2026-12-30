"""Hold every rule that applies to one novel only; no other module may name a novel."""

from __future__ import annotations

import re

from novel_engine.artifacts import chapter_dir
from novel_engine.files import atomic_write_json
from novel_engine.types import AppConfig


HGD_TITLE_MAP = {
    "Velora Art Museum": "พิพิธภัณฑ์ศิลปะเวโลรา",
    "Live Stream": "ไลฟ์สตรีม",
    "The lunatic with the sunglasses": "คนบ้าแว่นกันแดด",
    "The game that makes you scream": "เกมที่ทำให้กรีดร้อง",
    "Scream": "เสียงกรีดร้อง",
    "Quest Completed": "เควสต์สำเร็จ",
    "Your account has been reinstated": "บัญชีของคุณถูกคืนสถานะแล้ว",
    "Exit": "ทางออก",
    "Easy Clear?": "เคลียร์ง่าย?",
    "Easy Clear": "เคลียร์ง่าย",
    "Doppelganger": "ร่างคู่เหมือน",
    "Defiance": "การขัดขืน",
    "Third Order": "ลำดับที่สาม",
    "Prelude of the Gate": "บทนำของเกต",
    "The First Phase": "เฟสแรก",
    "The Requiem": "เรเควียม",
    "Anamnesis": "อะนัมเนซิส",
    "Orientation Day": "วันปฐมนิเทศ",
    "Return of the Jester": "การกลับมาของตัวตลก",
    "Masquerade ball": "งานเต้นรำสวมหน้ากาก",
    "The perfect piece": "ชิ้นงานสมบูรณ์แบบ",
    "The missing piece": "ชิ้นส่วนที่หายไป",
    "The world has changed": "โลกเปลี่ยนไปแล้ว",
    "Crying": "เสียงร้องไห้",
    "Little girl": "เด็กหญิงตัวน้อย",
    "Little Girl": "เด็กหญิงตัวน้อย",
    "App Update": "อัปเดตแอป",
    "Shepherd": "ผู้เลี้ยงแกะ",
    "Evolution": "วิวัฒนาการ",
    "Second Order": "ลำดับที่สอง",
    "The Conductor’s Trial": "บททดสอบของวาทยกร",
    "The Conductor's Trial": "บททดสอบของวาทยกร",
    "Guild Dinner": "มื้อค่ำของกิลด์",
    "First Trauma Patient": "ผู้ป่วยบาดแผลทางใจคนแรก",
    "Expedition": "การสำรวจ",
    "A Twisted Man": "ชายบิดเบี้ยว",
    "Expedition Squad": "หน่วยสำรวจ",
    "Silence": "ความเงียบ",
    "Butcher": "คนเชือด",
    "A Twisted Game": "เกมบิดเบี้ยว",
    "Escape": "หลบหนี",
    "Aftermath": "ผลพวง",
    "Game Developer Mode": "โหมดนักพัฒนาเกม",
    "New Project": "โปรเจกต์ใหม่",
    "Exchange": "การแลกเปลี่ยน",
    "Harmia Island": "เกาะฮาร์เมีย",
    "Photograph": "ภาพถ่าย",
    "Elderglen Junction": "ชุมทางเอลเดอร์เกลน",
    "The other side": "อีกฟากหนึ่ง",
    "Horrifying realization": "การตระหนักอันน่าสยดสยอง",
    "Horrifying Realization": "การตระหนักอันน่าสยดสยอง",
    "Return": "การกลับมา",
    "Testing new game": "ทดสอบเกมใหม่",
    "Launch of new game": "เปิดตัวเกมใหม่",
    "Multiplayer": "ระบบผู้เล่นหลายคน",
    "Multiplayer?": "เล่นหลายคน?",
    "Squad Leader": "หัวหน้ากลุ่ม",
    "Chaos": "ความโกลาหล",
    "Update": "อัปเดต",
    "Press Conference": "งานแถลงข่าว",
    "Phone": "โทรศัพท์",
    "First day as Squad Leader": "วันแรกในฐานะหัวหน้ากลุ่ม",
    "Board": "กระดาน",
    "Dinner with the Team Leader": "มื้อค่ำกับหัวหน้ากลุ่ม",
    "Setting the stage": "จัดฉาก",
    "VILE - 2013": "VILE - 2013",
    "VILE - 2013 [The Jester]": "VILE - 2013 [ตัวตลก]",
    "Bet": "เดิมพัน",
    "New Mission": "ภารกิจใหม่",
    "Happy Kids Orphanage": "สถานเลี้ยงเด็กกำพร้าแฮปปี้คิดส์",
    "The boy and the crayons": "เด็กชายกับสีเทียน",
    "Mr. Jingles": "มิสเตอร์จิงเกิลส์",
    "Mr Jingles": "มิสเตอร์จิงเกิลส์",
    "The basement": "ห้องใต้ดิน",
    "Puzzle": "ปริศนา",
    "The Origin": "จุดกำเนิด",
    "Not as it seems": "ไม่ใช่อย่างที่เห็น",
    "Inside a cartoon": "ในโลกการ์ตูน",
    "Rat": "หนู",
    "For the future": "เพื่ออนาคต",
    "Gathering Funds": "ระดมทุน",
    "Haunting": "การหลอกหลอน",
    "Freelancers": "ฟรีแลนซ์",
    "Virtual Reality": "ความเป็นจริงเสมือน",
    "Hourglass": "นาฬิกาทราย",
    "Loop": "ลูป",
    "Till my fingers fall off": "จนกว่านิ้วของผมจะหลุด",
    "Despair in perfection": "ความสิ้นหวังในความสมบูรณ์แบบ",
}

HGD_TITLE_RE = re.compile(r"^(?:Chapter|ตอนที่)\s+\d+\s+-\s+(.+?)(\s+\[\d+\])?\s*$")


def uses_hgd_titles(config: AppConfig) -> bool:
    return getattr(config, "novel_id", "") == "horror-game-developer"


def uses_irs_titles(config: AppConfig) -> bool:
    return getattr(config, "novel_id", "") == "infinite-regressor-stories"


def normalize_hgd_chapter_title(chapter_id: str, source_title: str) -> str | None:
    match = HGD_TITLE_RE.match(source_title.strip().lstrip("\ufeff#").strip())
    if not match:
        return None
    raw_title = match.group(1).strip()
    suffix = match.group(2) or ""
    thai_title = HGD_TITLE_MAP.get(raw_title)
    if not thai_title:
        return None
    chapter_number = _chapter_number_from_id(chapter_id)
    if chapter_number is None:
        return None
    return f"ตอนที่ {chapter_number} - {thai_title}{suffix}"


def looks_like_hgd_english_title(source_title: str) -> bool:
    return bool(HGD_TITLE_RE.match(source_title.strip().lstrip("\ufeff#").strip()))


def looks_like_irs_english_title(source_title: str) -> bool:
    return bool(re.match(r"^Chapter\s+\d+\s+-\s+\S+", source_title.strip().lstrip("\ufeff#").strip(), flags=re.IGNORECASE))


def write_hgd_title_sidecar(config: AppConfig, chapter_id: str, thai_title: str) -> None:
    sidecar_path = chapter_dir(config.workspace.work, chapter_id) / "title.json"
    atomic_write_json(
        sidecar_path,
        {
            "chapter_id": chapter_id,
            "thai_title": thai_title,
            "source": "pipeline_hgd_title_normalization",
        },
    )


def _chapter_number_from_id(chapter_id: str) -> int | None:
    match = re.fullmatch(r"ch(\d+)", chapter_id)
    if not match:
        return None
    return int(match.group(1))


_TDU_REPAIR_RULES: tuple[tuple[str, str], ...] = (
    (
        "แม้แต่คนที่ดูฉลาดที่สุดก็เพี้ยนไปแล้วงั้นเหรอ?",
        "แม้แต่คนที่ดูฉลาดที่สุดก็กลายเป็นคนทรยศไปแล้วงั้นเหรอ?",
    ),
    (
        "คำพูดท่อนนี้ไม่ใช่ ‘คำใบ้’",
        "คำพูดท่อนนี้ไม่ใช่ ‘คำตอบ’",
    ),
    (
        "คิดดูแล้วมีความเป็นไปได้สองทาง ไม่นี่เป็นเกมสุดท้าย ก็แปลว่า",
        "คิดดูแล้วมีความเป็นไปได้สองทาง ไม่ก็หมายความว่านี่คือเกมสุดท้าย หรือไม่ก็",
    ),
    ("\u0e09\u0e35\u0e0b\u0e35\u0e48\u0e22", "\u0e09\u0e35\u0e40\u0e0b\u0e35\u0e48\u0e22"),
    ("\u0e09\u0e35\u0e0b\u0e35\u0e48", "\u0e09\u0e35\u0e40\u0e0b\u0e35\u0e48\u0e22"),
    ("\u0e2e\u0e27\u0e32\u0e2d\u0e35\u0e42\u0e21\u0e48", "\u0e2b\u0e32\u0e19\u0e2d\u0e35\u0e42\u0e21\u0e48"),
    ("\u0e1e\u0e27\u0e01\u0e40\u0e02\u0e48\u0e32", "\u0e1e\u0e27\u0e01\u0e40\u0e02\u0e32"),
    ("\u0e1e\u0e27\u0e01\u0e40\u0e23\u0e21\u0e35", "\u0e1e\u0e27\u0e01\u0e40\u0e23\u0e32\u0e21\u0e35"),
    ("\u0e1e\u0e27\u0e01\u0e40\u0e23\u0e08\u0e30", "\u0e1e\u0e27\u0e01\u0e40\u0e23\u0e32\u0e08\u0e30"),
    ("\u0e1e\u0e27\u0e01\u0e40\u0e23\u0e17\u0e38\u0e01\u0e04\u0e19", "\u0e1e\u0e27\u0e01\u0e40\u0e23\u0e32\u0e17\u0e38\u0e01\u0e04\u0e19"),
    ("\u0e1e\u0e27\u0e01\u0e40\u0e23\u0e01\u0e47", "\u0e1e\u0e27\u0e01\u0e40\u0e23\u0e32\u0e01\u0e47"),
    ("\u0e1e\u0e27\u0e01\u0e40\u0e02\u0e01\u0e47", "\u0e1e\u0e27\u0e01\u0e40\u0e02\u0e32\u0e01\u0e47"),
    ("\u0e21\u0e32\u0e08\u0e08\u0e19\u0e16\u0e36\u0e07", "\u0e21\u0e32\u0e08\u0e19\u0e16\u0e36\u0e07"),
    ("\u0e04\u0e27\u0e32\u0e21\u0e0b\u0e37\u0e48\u0e2d\u0e2a\u0e31\u0e22\u0e4c", "\u0e04\u0e27\u0e32\u0e21\u0e0b\u0e37\u0e48\u0e2d\u0e2a\u0e31\u0e15\u0e22\u0e4c"),
    ("\u0e04\u0e48\u0e2d\u0e19\u0e01", "\u0e04\u0e48\u0e2d\u0e19\u0e02\u0e49\u0e32\u0e07"),
    ("\u0e41\u0e48\u0e41\u0e25\u0e49\u0e27", "\u0e41\u0e22\u0e48\u0e41\u0e25\u0e49\u0e27"),
    ("\u0e40\u0e02\u0e04\u0e48\u0e2d\u0e22", "\u0e40\u0e02\u0e32\u0e04\u0e48\u0e2d\u0e22"),
    ("\u0e40\u0e18\u0e08\u0e30", "\u0e40\u0e18\u0e2d\u0e08\u0e30"),
    ("\u0e40\u0e18\u0e40\u0e0a\u0e37\u0e48\u0e2d", "\u0e40\u0e18\u0e2d\u0e40\u0e0a\u0e37\u0e48\u0e2d"),
    ("\u0e1e\u0e27\u0e01\u0e40\u0e18\u0e25\u0e2d\u0e07", "\u0e1e\u0e27\u0e01\u0e40\u0e18\u0e2d\u0e25\u0e2d\u0e07"),
    ("\u0e40\u0e18\u0e01\u0e47", "\u0e40\u0e18\u0e2d\u0e01\u0e47"),
    ("\u0e40\u0e0a\u0e37\u0e48\u0e2d\u0e40\u0e18", "\u0e40\u0e0a\u0e37\u0e48\u0e2d\u0e40\u0e18\u0e2d"),
    ("\u0e40\u0e18\u0e14\u0e39", "\u0e40\u0e18\u0e2d\u0e14\u0e39"),
    ("\u0e40\u0e2b\u0e23?", "\u0e40\u0e2b\u0e23\u0e2d?"),
    ("\u0e40\u0e02\u0e49\u0e32\u0e23\u0e39\u0e49\u0e14\u0e35\u0e27\u0e48\u0e32", "\u0e40\u0e02\u0e32\u0e23\u0e39\u0e49\u0e14\u0e35\u0e27\u0e48\u0e32"),
    ("\u0e09\u0e35\u0e40\u0e0b\u0e35\u0e48\u0e22\u0e35\u0e48\u0e15\u0e32\u0e25\u0e07", "\u0e09\u0e35\u0e40\u0e0b\u0e35\u0e48\u0e22\u0e2b\u0e23\u0e35\u0e48\u0e15\u0e32\u0e25\u0e07"),
    ("\u0e09\u0e35\u0e40\u0e0b\u0e35\u0e48\u0e22\u0e37\u0e19\u0e2d\u0e22\u0e39\u0e48", "\u0e09\u0e35\u0e40\u0e0b\u0e35\u0e48\u0e22\u0e22\u0e37\u0e19\u0e2d\u0e22\u0e39\u0e48"),
)

_TDU_CHAPTER_REPAIR_RULES: dict[str, tuple[tuple[str, str], ...]] = {
    "ch012": (
        ("ตีหนึ่งสิบห้านาที", "บ่ายโมงสิบห้านาที"),
    ),
    "ch013": (
        ("ตัวอักษร '右' (ขวา)", "ตัวอักษร 'โย่ว' (ขวา)"),
        ("ตัวอักษร '口' ทั้งสิ้น", "ตัวอักษร 'โข่ว' (ปาก) ทั้งสิ้น"),
    ),
}


def apply_tdu_repairs(
    text: str,
    *,
    novel_id: str,
    chapter_id: str = "",
) -> tuple[str, list[dict[str, str]]]:
    """Repair only observed, source-backed TDU spelling/name variants."""
    if novel_id != "ten-day-ultimatum":
        return text, []
    repaired = text
    repairs: list[dict[str, str]] = []
    rules = (*_TDU_REPAIR_RULES, *_TDU_CHAPTER_REPAIR_RULES.get(chapter_id, ()))
    for source, target in rules:
        count = repaired.count(source)
        if not count:
            continue
        repaired = repaired.replace(source, target)
        repairs.append({"source": source, "target": target, "count": str(count)})
    return repaired, repairs
