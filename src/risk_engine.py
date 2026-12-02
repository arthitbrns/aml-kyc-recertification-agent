from datetime import datetime
from typing import Dict, Any, List


def compute_overall_risk(
    jurisdiction_risk: Dict[str, Any],
    ubo_over_25: List[Dict[str, Any]],
    bod_results: List[Dict[str, Any]],
    enforcement_result: Dict[str, Any],
) -> Dict[str, Any]:
    """
    Deterministic Risk Rating Engine: คำนวณเกรดความเสี่ยงรวมจากทุกโมดูล
    ลำดับความรุนแรง: WATCHLIST/PROHIBITED > HIGH > MEDIUM > LOW
    """
    reasons = []
    level = "LOW"  # LOW, MEDIUM, HIGH, WATCHLIST

    # 1. FATF Jurisdiction
    fatf = (jurisdiction_risk or {}).get("fatf_status", "UNKNOWN")
    if fatf == "FATF_BLACK_LIST":
        level = "WATCHLIST"
        reasons.append("ประเทศที่จดทะเบียนอยู่ใน FATF Black List")
    elif fatf == "FATF_GREY_LIST":
        if level != "WATCHLIST":
            level = "HIGH"
        reasons.append("ประเทศที่จดทะเบียนอยู่ใน FATF Grey List (ต้องทำ EDD)")

    # 2. Regulatory Enforcement & Watchlist
    if enforcement_result:
        enf_status = enforcement_result.get("watchlist_status", "CLEAR")
        if enf_status in ["WATCHLIST", "HIGH_RISK"] or enforcement_result.get("has_enforcement_action"):
            level = "WATCHLIST"
            reasons.append("พบประวัติการถูกปรับ/คำสั่งแก้ไขด้าน AML/CFT ในช่วง 3 ปีที่ผ่านมา (ต้องติดตามความเสี่ยงค้างคา)")

    # 3. BoD Screening (Sanctions / Adverse Media / PEP)
    for person in (bod_results or []):
        if person.get("sanctions_hit") == "YES":
            level = "WATCHLIST"
            reasons.append(f"กรรมการ/ผู้บริหาร ({person.get('name')}) มีรายชื่อตรงกับ Sanctions List")
        elif person.get("adverse_media") == "YES":
            if level != "WATCHLIST":
                level = "HIGH"
            reasons.append(f"พบข่าวลบ (Adverse Media) ของ {person.get('name')}")
        elif person.get("pep_status") == "YES":
            if level == "LOW":
                level = "MEDIUM"
            reasons.append(f"พบกรรมการ/ผู้บริหารที่มีสถานะ PEP ({person.get('name')})")

    # 4. UBO >= 25%
    if ubo_over_25:
        if level == "LOW":
            level = "MEDIUM"
        reasons.append(f"พบผู้ถือหุ้นตั้งแต่ 25% ขึ้นไปจำนวน {len(ubo_over_25)} ราย (ต้องยืนยันตัวตน UBO)")

    if not reasons:
        reasons.append("ไม่พบปัจจัยเสี่ยงสูงจาก FATF, Enforcement, UBO หรือรายชื่อกรรมการที่ตรวจสอบ")

    badge_map = {
        "LOW": "🟢 LOW",
        "MEDIUM": "🟡 MEDIUM",
        "HIGH": "🟠 HIGH (EDD Required)",
        "WATCHLIST": "🔴 WATCHLIST / HIGH RISK",
    }
    return {
        "level": level,
        "badge": badge_map[level],
        "reasons": reasons,
    }


def generate_executive_memo(
    bank_name: str,
    overall_risk: Dict[str, Any],
    jurisdiction_risk: Dict[str, Any],
    listed_exemption: Dict[str, Any],
    bod_results: List[Dict[str, Any]],
    enforcement_result: Dict[str, Any],
    rm_name: str = "Relationship Manager",
    rm_remarks: str = "",
) -> str:
    """สร้างร่าง Executive Summary Memo (1 ย่อหน้า) พร้อมก๊อปปี้ส่งอนุมัติ"""
    today = datetime.now().strftime("%Y-%m-%d %H:%M")
    fatf = (jurisdiction_risk or {}).get("fatf_status", "UNKNOWN")
    listed_str = (listed_exemption or {}).get("status", "N/A")
    pep_count = sum(1 for p in (bod_results or []) if p.get("pep_status") == "YES")
    enf_status = (enforcement_result or {}).get("watchlist_status", "Not Screened")
    reasons_text = "; ".join(overall_risk.get("reasons", []))

    memo = (
        f"[AML/KYC Annual Recertification Summary - {today}]\n"
        f"Counterparty Bank: {bank_name} | Overall Risk Rating: {overall_risk.get('badge')}\n"
        f"Jurisdiction (FATF): {fatf} | UBO Status: {listed_str} | "
        f"BoD Screened: {len(bod_results or [])} (PEP: {pep_count}) | Regulatory Enforcement: {enf_status}.\n"
        f"Key Risk Drivers: {reasons_text}.\n"
        f"Reviewed & Approved by: {rm_name or 'N/A'}"
    )
    if rm_remarks.strip():
        memo += f" | RM Remarks: {rm_remarks.strip()}"
    return memo


if __name__ == "__main__":
    risk = compute_overall_risk(
        {"fatf_status": "STANDARD"},
        [],
        [{"name": "Kobkarn Wattanavrangkul", "pep_status": "YES", "sanctions_hit": "NO", "adverse_media": "NO"}],
        {"has_enforcement_action": False, "watchlist_status": "CLEAR"},
    )
    print(risk)
    print("\n" + generate_executive_memo("Kasikornbank PCL", risk, {"fatf_status": "STANDARD"}, {"status": "EXEMPT (Listed Entity)"}, [{"pep_status": "YES"}], {"watchlist_status": "CLEAR"}, "Arthit B.", "Proceed with standard annual review."))