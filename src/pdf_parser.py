import base64
import os
from typing import Dict, List, Any
import fitz  # PyMuPDF


# คีย์เวิร์ดสำหรับคัดหน้า AML / Sanctions / ข้อมูลทั่วไปของธนาคาร
AML_KEYWORDS = [
    "anti-money laundering", "aml", "cft", "sanctions", "ofac", "fatf",
    "wolfsberg", "know your customer", "kyc", "counter-terrorism",
    "bank of thailand", "regulator", "chief executive officer", "chairman",
    "ป้องกันและปราบปรามการฟอกเงิน", "การฟอกเงิน", "คว่ำบาตร", "ธนาคารแห่งประเทศไทย"
]

# คีย์เวิร์ดสำหรับคัดหน้าโครงสร้างผู้ถือหุ้น / UBO / แผนผังองค์กร
UBO_KEYWORDS = [
    "major shareholders", "shareholding structure", "beneficial owner", "ubo",
    "organization chart", "group structure", "top 10 shareholders", "shareholders",
    "ผู้ถือหุ้นรายใหญ่", "โครงสร้างการถือหุ้น", "โครงสร้างกลุ่มธุรกิจ", "แผนผังองค์กร"
]


def _score_page(text_lower: str, keywords: List[str]) -> int:
    """ให้คะแนนหน้าเอกสารตามจำนวนคีย์เวิร์ดที่พบ"""
    return sum(1 for kw in keywords if kw in text_lower)


def _render_page_to_base64(page: fitz.Page, dpi: int = 150) -> str:
    """แปลงหน้า PDF เป็นรูปภาพ PNG และเข้ารหัส Base64 สำหรับ Vision LLM"""
    pix = page.get_pixmap(dpi=dpi)
    img_bytes = pix.tobytes("png")
    return base64.b64encode(img_bytes).decode("utf-8")


def parse_kyc_pdf(
    pdf_path: str,
    max_aml_pages: int = 10,
    max_ubo_pages: int = 3
) -> Dict[str, Any]:
    """
    อ่านไฟล์ PDF และคัดกรองเฉพาะหน้าที่เกี่ยวข้องกับ AML/KYC และ UBO/Org Chart
    """
    if not os.path.exists(pdf_path):
        raise FileNotFoundError(f"ไม่พบไฟล์ PDF ที่: {pdf_path}")

    doc = fitz.open(pdf_path)
    total_pages = len(doc)

    aml_scored = []
    ubo_scored = []

    for i, page in enumerate(doc):
        page_num = i + 1
        text = page.get_text("text") or ""
        text_lower = text.lower()

        aml_score = _score_page(text_lower, AML_KEYWORDS)
        if aml_score > 0:
            aml_scored.append((aml_score, page_num, text))

        ubo_score = _score_page(text_lower, UBO_KEYWORDS)
        if ubo_score > 0:
            ubo_scored.append((ubo_score, page_num, text))

    # เรียงตามคะแนนสูงสุด แล้วคัดมาเฉพาะ Top N หน้า
    aml_scored.sort(key=lambda x: x[0], reverse=True)
    top_aml = sorted(aml_scored[:max_aml_pages], key=lambda x: x[1])

    ubo_scored.sort(key=lambda x: x[0], reverse=True)
    top_ubo = sorted(ubo_scored[:max_ubo_pages], key=lambda x: x[1])

    # รวมข้อความหน้า AML พร้อมป้ายเลขหน้า (ให้ LLM อ้างอิง page_number ได้)
    aml_pages_nums = [p[1] for p in top_aml]
    aml_text_chunks = [f"--- Page {p[1]} ---\n{p[2]}" for p in top_aml]

    # รวมข้อความ + แปลงรูป Base64 สำหรับหน้า UBO / Org Chart
    ubo_pages_nums = [p[1] for p in top_ubo]
    ubo_text_chunks = [f"--- Page {p[1]} ---\n{p[2]}" for p in top_ubo]
    ubo_images_b64 = [_render_page_to_base64(doc[p[1] - 1]) for p in top_ubo]

    doc.close()

    return {
        "pdf_path": pdf_path,
        "total_pages": total_pages,
        "aml_page_numbers": aml_pages_nums,
        "aml_text": "\n\n".join(aml_text_chunks),
        "ubo_page_numbers": ubo_pages_nums,
        "ubo_text": "\n\n".join(ubo_text_chunks),
        "ubo_images_b64": ubo_images_b64,
    }


if __name__ == "__main__":
    # ทดสอบรันกับไฟล์ KBANK 56-1 One Report
    sample_pdf = os.path.join("data", "sample_pdfs", "KBANK 56-1 One Report.pdf")
    print(f"กำลังอ่านไฟล์: {sample_pdf} ...")

    result = parse_kyc_pdf(sample_pdf)

    print(f"\n✅ อ่านสำเร็จ! จำนวนหน้าทั้งหมด: {result['total_pages']} หน้า")
    print(f"📄 คัดหน้า AML/KYC ได้ {len(result['aml_page_numbers'])} หน้า: {result['aml_page_numbers']}")
    print(f"📊 คัดหน้า UBO/ผู้ถือหุ้น ได้ {len(result['ubo_page_numbers'])} หน้า: {result['ubo_page_numbers']}")
    print(f"🖼️ แปลงภาพ Base64 สำหรับ Vision LLM ได้: {len(result['ubo_images_b64'])} ภาพ")
    print(f"📝 ความยาวข้อความ AML รวม: {len(result['aml_text']):,} ตัวอักษร")