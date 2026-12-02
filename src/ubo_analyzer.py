from typing import Dict, Any, List


def check_listed_exemption(legal_name: str, aml_text: str = "") -> Dict[str, Any]:
    """
    ตรวจสอบข้อยกเว้นบริษัทจดทะเบียนในตลาดหลักทรัพย์ (Listed Entity Exemption)
    ตามเกณฑ์ AML/KYC สำหรับสถาบันการเงิน
    """
    combined = f"{legal_name} {aml_text[:5000]}".lower()
    listed_keywords = [
        "public company limited",
        "plc",
        "จำกัด (มหาชน)",
        "บมจ.",
        "stock exchange of thailand",
        "listed on the stock exchange",
        "set:",
    ]
    matched = [kw for kw in listed_keywords if kw in combined]

    if matched:
        return {
            "is_listed_exempt": True,
            "status": "EXEMPT (Listed Entity)",
            "matched_evidence": matched[:3],
            "note": "เป็นบริษัทมหาชน/จดทะเบียนในตลาดหลักทรัพย์ ได้รับข้อยกเว้นการเจาะ UBO รายบุคคล (Listed Entity Exemption) ตามเกณฑ์มาตรฐาน",
        }
    return {
        "is_listed_exempt": False,
        "status": "FULL_UBO_REQUIRED",
        "matched_evidence": [],
        "note": "ไม่พบหลักฐานการจดทะเบียนในตลาดหลักทรัพย์ ต้องตรวจสอบ UBO ที่ถือหุ้นทางตรง/ทางอ้อม >= 25%",
    }


def calculate_indirect_ubo(ownership_chains: List[Dict[str, Any]], threshold: float = 25.0) -> List[Dict[str, Any]]:
    """
    คำนวณสัดส่วนการถือหุ้นทางอ้อมหลายชั้น (Multi-Tier Indirect Ownership)
    ตัวอย่าง input: [{"name": "Mr. A", "tiers": [60.0, 50.0]}] -> 60% * 50% = 30.0% (>= 25% = UBO)
    """
    results = []
    for item in ownership_chains:
        name = item.get("name", "Unknown")
        tiers = item.get("tiers", [])
        if not tiers:
            continue

        effective = 1.0
        for pct in tiers:
            effective *= (float(pct) / 100.0)
        effective_pct = round(effective * 100.0, 2)

        results.append({
            "beneficial_owner": name,
            "ownership_tiers_%": " × ".join(f"{t}%" for t in tiers),
            "effective_ownership_%": effective_pct,
            "is_ubo": effective_pct >= threshold,
            "status": "🔴 UBO (>= 25%)" if effective_pct >= threshold else "🟢 Below 25%",
        })
    return results


if __name__ == "__main__":
    print("--- 1. Listed Exemption ---")
    print(check_listed_exemption("Bangkok Bank Public Company Limited"))
    print("\n--- 2. Multi-Tier Indirect UBO ---")
    sample_chains = [
        {"name": "Mr. Somchai (via Holding A)", "tiers": [60, 50]},
        {"name": "Ms. Suda (via Holding B -> Sub C)", "tiers": [40, 50, 80]},
    ]
    for r in calculate_indirect_ubo(sample_chains):
        print(r)