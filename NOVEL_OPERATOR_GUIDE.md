# Novel Operator Guide

คู่มือสั่งงานระบบแปลนิยายให้ได้มาตรฐานและมีประสิทธิภาพ

## Runtime ปัจจุบัน: Lean

คำสั่งทุกเรื่องเลือก `.system/config.yaml` ของเรื่องนั้นอย่างชัดเจน ใช้ runtime กลางที่ `Novel/novel_pipeline/` ไม่เรียก pipeline จากโฟลเดอร์ DSE

ขั้นตอนกลาง: แทนคำที่อนุมัติแล้วในสำเนาต้นฉบับ -> แปล literal เป็น block -> รวมทั้งตอนและ refine ตาม voice ของเรื่อง -> QA เทียบต้นฉบับเดิม -> format แบบ local -> guardrails/Sentinel บน staging -> ส่งเข้า `05_Output`

หลังจบตอน AI เสนอคำศัพท์พร้อมหลักฐานไว้ให้ตรวจ ไม่อนุมัติลง glossary จริงเอง การ publish ยังต้อง spot-check และผ่าน MoonRead verification ก่อน

```powershell
novel-pipeline --config "Horror Game Developers/.system/config.yaml" lean-run --chapters ch271-ch275 --run-id hgd-ch271-ch275-lean-v1
novel-pipeline --config "Horror Game Developers/.system/config.yaml" status --run-id hgd-ch271-ch275-lean-v1
novel-pipeline --config "Horror Game Developers/.system/config.yaml" resume --run-id hgd-ch271-ch275-lean-v1
```

## หลักสั้นที่สุด

### สถานะและข้อผิดพลาดที่หลุดถึงคนอ่าน

ใช้ `python scripts/workspace_health.py status` แทนการคัดลอกยอดตอนลงเอกสาร:
registry คือขอบเขต reader ที่ตั้งใจไว้ ไม่ใช่จำนวนไฟล์ local และไม่ใช่ผลตรวจเว็บสด
ใช้ `reports --query <scope>` หา evidence ล่าสุด และ `quality` ดู incident ที่คนอ่านพบ
หลังตรวจ release บนเว็บจริงแล้ว เพิ่ม publication cohort พร้อม revision/URL/evidence
ใน `00_Config/quality_incidents.json` แล้วบันทึก reader incident ด้วย ID เดิมไม่ซ้ำ
การ generate ซ้ำไม่นับเป็น publish ใหม่ ประวัติย้อนหลังที่ไม่ครบจะแสดงเป็น lower bound
ไม่แสดงเป็นอัตราความผิดพลาดที่แน่นอน ดูขั้นตรวจใน [คู่มือตรวจสถานะ](.agents/skills/novel-verify/references/features/workspace-health.md)

### โมเดล OpenCode Go ที่เลือกใช้

| งาน | โมเดลหลัก | Reasoning | เหตุผลในการเลือกเริ่มต้น |
| --- | --- | --- | --- |
| แปล literal / สแกนศัพท์ / เก็บศัพท์หลังจบตอน | Claude Haiku 5.5 | low | เน้นถ่ายทอดและดึงข้อมูลตรงตามข้อความ |
| เสนอคำแปลศัพท์ | Claude Haiku 5.5 | medium | ต้องแยกความหมายและบริบทก่อนเสนอ |
| Refine / QA | DeepSeek V4.1 Flash | high | เทียบความหมาย ความครบถ้วน และความต่อเนื่องทั้งตอน |
| Worker รันและซ่อม pipeline | DeepSeek V4.1 Flash | high | วิเคราะห์หลักฐานและเลือกขั้นซ่อม; ใช้ max เฉพาะคำสั่งที่จำเป็น |
| Format / fetch | local / source adapter | ไม่ใช้โมเดล | คงพฤติกรรม Lean เดิม |

Fallback ใช้อีกโมเดลตาม `.system/providers.yaml` เท่านั้น โดย QA/refine fallback
ใช้ Haiku high ไม่มีการย้อนกลับไปใช้เครดิต OpenRouter หรือ provider อื่นอัตโนมัติ
ตารางนี้เป็นจุดเริ่มทดลอง ไม่ใช่ผลพิสูจน์ว่าแต่ละโมเดลดีที่สุด

เชื่อม Go ผ่าน `/connect` ของ OpenCode โดยไม่ใส่ key ใน repository ก่อนงานจริงต้อง
ตรวจ allowance และ Extra Usage ให้ไม่ใช้เครดิตที่ยังไม่อนุมัติ การเปลี่ยน provider
ทำให้ checkpoint hash เก่าใช้ต่อไม่ได้โดยอัตโนมัติ จึงต้องตรวจแผน rerun ก่อน resume
ดูคำสั่งตรวจที่ `.agents/skills/novel-verify/references/features/provider-routing.md`

### การกำหนดขอบเขตงาน

เวลาจะสั่งงาน ให้บอก 4 อย่างนี้ก่อนเสมอ:

1. **เรื่องอะไร**  
   เช่น Deep Sea Embers, Horror Game Developer, Infinite Regressor Stories หรือนิยายเรื่องใหม่

2. **ต้องการทำอะไร**  
   แปลต่อ / ซ่อมตอน / setup เรื่องใหม่ / publish MoonRead / ตรวจคุณภาพ

3. **ช่วงไหน**  
   เช่น `ch211-ch215`, ตอน 164, ตอน 1-50

4. **ผลลัพธ์ที่ต้องการ**  
   เช่น แปลเสร็จแล้วอัป MoonRead, ซ่อมเฉพาะคำผิด, ตรวจสาเหตุและป้องกันไม่ให้เกิดซ้ำ

## 1. สั่งแปลนิยายต่อ

ใช้คำสั่งประมาณนี้:

```text
ช่วยแปล [ชื่อเรื่อง] ตอน [ช่วงตอน] ให้หน่อย
ใช้ workflow มาตรฐาน:
- ใช้ Lean และ glossary ที่อนุมัติแล้วของเรื่อง
- refine ทั้งตอนตาม voice profile ของเรื่อง
- แปลเป็น bounded batch
- รัน output guardrails + Sentinel
- spot-check หลังจบ batch
- publish ขึ้น MoonRead
- commit/push git
- ถ้าเจอ QA hard-fail/provider failure/manual prompt ให้หยุดและรายงานก่อน
```

ตัวอย่าง:

```text
ช่วยแปล Deep Sea Embers ch211-ch215 ให้หน่อย
ทำตาม workflow มาตรฐาน แปลเสร็จแล้วอัป MoonRead และ push git
```

ระบบควรทำ:

- ตรวจ raw source, title และ glossary ที่อนุมัติแล้ว
- ใช้ Lean และเก็บคำศัพท์ใหม่เป็น proposed หลังจบตอน
- แปลแบบ bounded batch
- หยุดถ้าเจอปัญหา
- ตรวจ output
- รัน Sentinel
- spot-check
- publish MoonRead
- commit/push

ขนาด batch ที่แนะนำตอนนี้คือ **5 ตอนต่อ batch** เช่น `ch211-ch215`, `ch216-ch220`

อย่าสั่งแปลยาวเกินไปในครั้งเดียว เพราะเพิ่มความเสี่ยงเรื่อง provider timeout, QA hard-fail, glossary drift, และ recovery ที่ซับซ้อนขึ้น

## 2. สั่งซ่อมนิยายสักตอน

ใช้คำสั่งประมาณนี้:

```text
ช่วยตรวจและซ่อม [ชื่อเรื่อง] ตอน [เลขตอน]
ปัญหาคือ [อธิบายปัญหา]
ให้ทำ 4 อย่าง:
1. ระบุสาเหตุ
2. แก้เฉพาะจุดที่จำเป็น
3. รัน guardrails/Sentinel
4. วางกลไกป้องกันถ้าปัญหานี้อาจเกิดซ้ำ
แล้ว publish MoonRead + commit/push ถ้าแก้ product output
```

ตัวอย่าง:

```text
ช่วยตรวจและซ่อม HGD ตอน 224
ปัญหาคือคำว่า เจ้าสำนัก โผล่มา ทั้งที่ควรเป็นหัวหน้าแผนก
ระบุสาเหตุ แก้ให้ถูก ตรวจ Sentinel แล้วอัป MoonRead + push git
```

ระบบควรทำ:

- เทียบ final output กับ source/artifacts
- ตรวจ glossary ที่เกี่ยวข้อง
- แยกว่าปัญหาเป็นแค่ตอนเดียว, glossary ผิด, prompt/routing ผิด, guardrail ยังจับไม่ได้, หรือ MoonRead generated stale
- ซ่อม output/artifact เท่าที่จำเป็น
- เพิ่ม guardrail/test ถ้าเป็นปัญหาซ้ำได้
- regenerate MoonRead
- verify
- commit/push

ถ้ามีตัวอย่างประโยค ให้ส่งมาด้วย เช่น:

```text
ตอน 203 มีคำว่า “กู” หลุดมา
ควรเป็นเสียงพระเอกสุภาพ ใช้ “ผม”
ช่วยตรวจว่ามีจุดอื่นในช่วงเดียวกันไหม
```

## 3. Setup นิยายเรื่องใหม่

ใช้คำสั่งประมาณนี้:

```text
ช่วย setup นิยายใหม่:
ชื่อเรื่อง: [ชื่อ]
ลิงก์ข้อมูล/รีวิว: [ลิงก์ NovelUpdates หรืออื่นๆ]
ลิงก์ต้นฉบับสำหรับ fetch: [ลิงก์ chapter 1 หรือ index]
ภาษา source: [จีน/อังกฤษ/อื่นๆ ถ้ารู้]
เป้าหมาย: แปลเป็นไทยและขึ้น MoonRead

ให้ทำตาม new novel setup:
- สร้าง/ตรวจ novel profile
- research เรื่องและแนว
- setup fetch adapter/playbook
- fetch raw source ให้ได้มากที่สุดก่อน
- validate chapter sequence
- ทำ bounded Lean pilot ขนาดเล็กและตรวจ voice ของเรื่อง
- สรุปปัญหา pipeline
- เสนอ production batch แรก
```

ตัวอย่าง:

```text
ช่วย setup นิยายใหม่

ชื่อ: I'm an Infinite Regressor, But I've Got Stories to Tell
ข้อมูลเรื่อง: https://www.novelupdates.com/series/im-an-infinite-regressor-but-ive-got-stories-to-tell/
ลิงก์ fetch: https://wetriedtls.com/series/im-an-infinite-regressor-but-ive-got-stories-to-tell/chapter-1
เป้าหมาย: แปลไทยและขึ้น MoonRead

fetch ให้ได้มากที่สุดก่อน แล้วทำ bounded Lean pilot ขนาดเล็ก
```

ระบบควรทำ:

1. research เรื่อง
2. ทำ novel profile
3. ตรวจแหล่ง fetch
4. fetch raw source
5. ตรวจ chapter gaps
6. เตรียม glossary ตั้งต้น, title sidecars และ voice profile ของเรื่อง
7. แปล pilot ขนาดเล็กจาก raw source ด้วย Lean กลาง
8. ตรวจ QA, guardrails, Sentinel และอ่านเทียบต้นฉบับ
9. ปรับ voice ของเรื่องเฉพาะที่มีหลักฐาน แล้วทดสอบซ้ำถ้าจำเป็น
10. สรุปว่าเริ่ม production ได้หรือยัง

Pilot ใช้ตรวจบริบทและ voice ของเรื่อง ไม่บังคับ Libra 20 ตอนหรือ OOS อีกต่อไป วิธีเหล่านั้นเป็นงานวิจัยที่สั่งแยกได้เมื่อจำเป็นต้องวัดการเปลี่ยนระบบกลาง

## 4. Publish MoonRead อย่างเดียว

ใช้คำสั่งประมาณนี้:

```text
ช่วยอัป [ชื่อเรื่อง] ตอน [ช่วงตอน] ขึ้น MoonRead
ใช้ generated content จาก output ที่ตรวจแล้ว
รัน publish:verify, Sentinel, lint, build, smoke
แล้ว commit/push
```

## 5. ตรวจคุณภาพหลายตอน

ใช้คำสั่งประมาณนี้:

```text
ช่วย audit คุณภาพ [ชื่อเรื่อง] ตอน [ช่วงตอน]
ตรวจ:
- glossary consistency
- ชื่อตัวละคร
- สรรพนาม
- ภาษาอังกฤษ/จีนหลุด
- paragraph density
- title
- truncation/omission
- MoonRead rendering
ถ้าเจอ pattern ซ้ำ ให้เสนอหรือเพิ่ม guardrail
```

## กฎที่ควรใส่ในคำสั่งงานใหญ่

ใส่ประโยคนี้เสมอ:

```text
ถ้าเจอ manual prompt, QA hard-fail, provider failure, Sentinel blocker/major, หรือ scope หลุด ให้หยุดและรายงานก่อน อย่า force-accept เอง
```

ประโยคนี้ช่วยกันงานเสียแบบเงียบๆ

## รูปแบบคำสั่งที่ดีที่สุด

### แปลต่อ

```text
ช่วยแปล [เรื่อง] [ช่วงตอน] ให้เสร็จ
ใช้ workflow มาตรฐานแบบ bounded batch
แปลเสร็จตรวจ guardrails + Sentinel + spot-check
publish MoonRead และ push git
หยุดถ้าเจอ hard-fail/provider failure/manual prompt
```

### ซ่อมตอน

```text
ช่วยซ่อม [เรื่อง] ตอน [เลขตอน]
ปัญหา: [รายละเอียด]
ให้ระบุสาเหตุ แก้เท่าที่จำเป็น ตรวจซ้ำ เพิ่ม prevention ถ้าควร แล้ว publish/push
```

### Setup เรื่องใหม่

```text
ช่วย setup นิยายใหม่
ชื่อ:
ลิงก์ข้อมูล:
ลิงก์ fetch:
ภาษา source:
เป้าหมาย:
ให้ fetch raw ให้มากที่สุดก่อน เตรียม voice/glossary/title แล้วทำ bounded Lean pilot
```

## สถานะระบบที่เหมาะกับการใช้งานตอนนี้

เหมาะกับ:

- แปล batch ละ 5 ตอน
- ซ่อม quality issue แบบมีหลักฐาน
- publish MoonRead
- setup นิยายใหม่ด้วย bounded Lean pilot
- ตรวจซ้ำด้วย Sentinel/guardrails

ยังไม่ควรใช้กับ:

- แปลยาว 100 ตอนแบบปล่อยไม่เฝ้า
- parallel translate/refine/QA แบบไม่จำกัด
- force-accept QA hard-fail โดยไม่ตรวจ
- publish โดยไม่รัน MoonRead verify

สรุป: ใช้คู่มือนี้เป็นรูปแบบการสั่งงานมาตรฐาน เพื่อให้ระบบทำงานเป็นขั้นตอน ตรวจสอบได้ และลดปัญหาซ้ำระหว่างนิยายหลายเรื่อง
