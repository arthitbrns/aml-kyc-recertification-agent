import json
import os
import time
from typing import Dict, Any
from dotenv import load_dotenv
from langchain_openai import ChatOpenAI
from langchain_core.messages import HumanMessage, SystemMessage

load_dotenv()

WEB_SEARCH_MODEL = "perplexity/sonar"


def _get_sonar_llm() -> ChatOpenAI:
    api_key = os.getenv("OPENROUTER_API_KEY")
    if not api_key:
        raise ValueError("ไม่พบ OPENROUTER_API_KEY ในไฟล์ .env")
    return ChatOpenAI(
        model=WEB_SEARCH_MODEL,
        temperature=0.0,
        max_tokens=700,
        api_key=api_key,
        base_url="https://openrouter.ai/api/v1",
    )


def screen_regulatory_enforcement(bank_name: str) -> Dict[str, Any]:
    """
    ตรวจสอบประวัติการถูกปรับหรือคำสั่งแก้ไขด้าน AML/CFT ย้อนหลัง 3 ปี
    พร้อมประเมินความเสี่ยงค้างคา 4 ด้านเพื่อจัดสถานะ Watchlist
    """
    llm = _get_sonar_llm()

    system_prompt = (
        "You are a Senior Financial Institutions (FI) AML/KYC Compliance Officer. "
        "Search the web for regulatory enforcement actions, AML/CFT fines, or consent orders "
        "against the given bank in the past 3 years (e.g., by BOT, MAS, HKMA, Fed, FinCEN, FCA). "
        "Return ONLY a valid JSON object (no markdown fences) with these exact keys:\n"
        "- bank_name: string\n"
        "- has_enforcement_action: boolean (true/false)\n"
        "- watchlist_status: 'CLEAR' | 'WATCHLIST' | 'HIGH_RISK'\n"
        "- fines_summary: string (1-2 sentences summarizing any fine/enforcement, or 'No major AML/CFT enforcement actions found in the past 3 years.')\n"
        "- residual_risks: object with 4 boolean/string keys assessing remaining risk even if fines were paid: "
        "internal_control_gaps, heightened_scrutiny, ongoing_litigation, reputational_impact\n"
        "- sources: list of up to 2 source URLs if enforcement found, else []"
    )
    user_prompt = (
        f"Check regulatory enforcement actions and AML/CFT fines in the past 3 years for: {bank_name}. "
        "If any fine or sanction is found, assess the 4 residual risks (internal control gaps awaiting validation, "
        "heightened regulatory scrutiny, ongoing legal/investigation risk, and reputational impact on institutional clients)."
    )

    t0 = time.time()
    resp = llm.invoke([
        SystemMessage(content=system_prompt),
        HumanMessage(content=user_prompt),
    ])
    latency = round(time.time() - t0, 2)

    raw_text = resp.content.strip().replace("```json", "").replace("```", "").strip()
    try:
        parsed = json.loads(raw_text)
    except json.JSONDecodeError:
        parsed = {
            "bank_name": bank_name,
            "has_enforcement_action": False,
            "watchlist_status": "WATCHLIST",
            "fines_summary": f"ไม่สามารถแปลง JSON ได้ กรุณาตรวจด้วยตนเอง: {raw_text[:150]}",
            "residual_risks": {
                "internal_control_gaps": "Needs Review",
                "heightened_scrutiny": "Needs Review",
                "ongoing_litigation": "Needs Review",
                "reputational_impact": "Needs Review",
            },
            "sources": [],
        }

    usage = getattr(resp, "usage_metadata", None) or {}
    parsed["tokens"] = usage.get("total_tokens", 0)
    parsed["latency_sec"] = latency
    return parsed


if __name__ == "__main__":
    print("🚀 ทดสอบตรวจประวัติ Regulatory Enforcement & Watchlist...")
    res = screen_regulatory_enforcement("Bangkok Bank Public Company Limited")
    print(json.dumps(res, indent=2, ensure_ascii=False))