from typing import List, Optional
from pydantic import BaseModel, Field


class GroundedField(BaseModel):
    """โครงสร้างมาตรฐานสำหรับทุกฟิลด์ที่ต้องมีหลักฐานอ้างอิง (Grounding)"""
    found: bool = Field(
        description="True หากพบข้อมูลนี้ในเอกสารอย่างชัดเจน, False หากไม่พบ"
    )
    quote: str = Field(
        default="",
        description="คัดลอกประโยคจากเอกสารต้นฉบับแบบคำต่อคำ (Verbatim) เพื่อใช้เป็นหลักฐาน หากไม่พบให้ใส่ค่าว่าง"
    )
    page_number: Optional[int] = Field(
        default=None,
        description="เลขหน้าที่พบข้อมูล (ดูจากป้าย --- Page X ---)"
    )
    answer: str = Field(
        default="Not Found",
        description="สรุปคำตอบที่สกัดได้ให้กระชับ หากไม่พบให้ใส่ 'Not Found'"
    )


class ShareholderInfo(BaseModel):
    """ข้อมูลผู้ถือหุ้นแต่ละรายสำหรับนำไปเช็กเกณฑ์ UBO >= 25% ด้วยโค้ด Python"""
    name: str = Field(description="ชื่อผู้ถือหุ้น (บุคคลหรือนิติบุคคล)")
    share_percentage: Optional[float] = Field(
        default=None,
        description="สัดส่วนการถือหุ้นเป็นตัวเลขเปอร์เซ็นต์ เช่น 32.5 (ไม่ต้องใส่เครื่องหมาย %)"
    )
    quote: str = Field(
        default="",
        description="ข้อความหรือบรรทัดในตาราง/แผนผังที่ระบุสัดส่วนหุ้นนี้"
    )


class AMLFindings(BaseModel):
    """ผลลัพธ์จาก Node 2A (AML Reader Node) - สกัดข้อมูลจากข้อความ PDF"""
    legal_name: GroundedField = Field(description="ชื่อเต็มทางกฎหมายของธนาคาร/สถาบันการเงิน")
    country_of_incorporation: GroundedField = Field(description="ประเทศที่จดทะเบียนจัดตั้ง")
    primary_regulator: GroundedField = Field(description="หน่วยงานกำกับดูแลหลัก เช่น MAS, BOT, HKMA")
    aml_policy: GroundedField = Field(description="นโยบายหรือกรอบการป้องกันการฟอกเงิน (AML/CFT)")
    sanctions_compliance: GroundedField = Field(description="การปฏิบัติตามมาตรการคว่ำบาตร (Sanctions เช่น OFAC, UN, EU)")
    fatf_or_wolfsberg: GroundedField = Field(description="การอ้างอิงมาตรฐาน FATF หรือ Wolfsberg")
    key_executives: GroundedField = Field(description="รายชื่อผู้บริหารระดับสูงหรือประธานกรรมการ (CEO / Chairman)")


class UBOFindings(BaseModel):
    """ผลลัพธ์จาก Node 2B (UBO Vision/Shareholding Node) - สกัดโครงสร้างผู้ถือหุ้น"""
    shareholders: List[ShareholderInfo] = Field(
        default_factory=list,
        description="รายชื่อผู้ถือหุ้นรายใหญ่ทั้งหมดที่ปรากฏในตารางหรือแผนผัง Org Chart"
    )
    notes: str = Field(
        default="",
        description="หมายเหตุเพิ่มเติม เช่น โครงสร้างซับซ้อน ภาพไม่ชัด หรือมีข้อมูลอยู่ใน Footnote"
    )