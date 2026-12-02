from typing import Dict, Any

# รายชื่อประเทศอ้างอิงตาม FATF (สามารถอัปเดตเพิ่ม/ลดได้ตามประกาศล่าสุดของ FATF)
FATF_BLACK_LIST = {
    "north korea", "dprk", "iran", "myanmar"
}

FATF_GREY_LIST = {
    "algeria", "angola", "bulgaria", "burkina faso", "cameroon", "cote d'ivoire",
    "croatia", "democratic republic of the congo", "haiti", "kenya", "lebanon",
    "mali", "monaco", "mozambique", "namibia", "nigeria", "philippines",
    "senegal", "south africa", "south sudan", "syria", "tanzania", "venezuela",
    "vietnam", "yemen"
}


def check_jurisdiction_risk(country_text: str) -> Dict[str, Any]:
    """
    Deterministic Python Guardrail: ตรวจสอบความเสี่ยงประเทศที่จดทะเบียน
    เทียบกับบัญชี FATF Black List และ Grey List
    """
    if not country_text or country_text.strip().lower() in ["not found", "none", ""]:
        return {
            "country_input": country_text,
            "fatf_status": "UNKNOWN",
            "risk_level": "NEEDS_REVIEW",
            "action": "ไม่พบประเทศที่จดทะเบียน กรุณาให้ RM ตรวจสอบด้วยตนเอง",
        }

    normalized = country_text.strip().lower()

    for country in FATF_BLACK_LIST:
        if country in normalized:
            return {
                "country_input": country_text,
                "fatf_status": "FATF_BLACK_LIST",
                "risk_level": "PROHIBITED / CRITICAL",
                "action": "ห้ามทำธุรกรรมหรือต้องขออนุมัติระดับสูง (Call for Action)",
            }

    for country in FATF_GREY_LIST:
        if country in normalized:
            return {
                "country_input": country_text,
                "fatf_status": "FATF_GREY_LIST",
                "risk_level": "HIGH (EDD Required)",
                "action": "ต้องทำ Enhanced Due Diligence (EDD) เพิ่มเติม",
            }

    return {
        "country_input": country_text,
        "fatf_status": "STANDARD",
        "risk_level": "LOW / STANDARD",
        "action": "ไม่อยู่ในบัญชี FATF Black/Grey List (ดำเนินการตามขั้นตอนปกติ)",
    }


if __name__ == "__main__":
    for test_c in ["Thailand", "Myanmar", "Vietnam", "Not Found"]:
        print(check_jurisdiction_risk(test_c))