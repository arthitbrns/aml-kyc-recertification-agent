import json
import os
import time
from concurrent.futures import ThreadPoolExecutor
from typing import Dict, Any, List
from dotenv import load_dotenv
from langchain_openai import ChatOpenAI
from langchain_core.messages import HumanMessage, SystemMessage

load_dotenv()

# ใช้ perplexity/sonar บน OpenRouter เพราะค้นเว็บได้ในตัวและราคาประหยัด
WEB_SEARCH_MODEL = "perplexity/sonar"


def _get_sonar_llm() -> ChatOpenAI:
    api_key = os.getenv("OPENROUTER_API_KEY")
    if not api_key:
        raise ValueError("ไม่พบ OPENROUTER_API_KEY ในไฟล์ .env")
    return ChatOpenAI(
        model=WEB_SEARCH_MODEL,
        temperature=0.0,
        max_tokens=600,  # คุมงบให้ตอบกระชับเป็น JSON
        api_key=api_key,
        base_url="https://openrouter.ai/api/v1",
    )


def screen_single_person(name: str, organization: str) -> Dict[str, Any]:
    """คัดกรองกรรมการ 1 คน: เช็ก PEP, Sanctions, Adverse Media จากเว็บจริง"""
    llm = _get_sonar_llm()

    system_prompt = (
        "You are an Institutional AML/KYC Compliance Officer. "
        "Search the web for the given Board Member / Executive and return ONLY a valid JSON object "
        "(no markdown code fences) with these exact keys:\n"
        "- name: string\n"
        "- pep_status: 'YES' | 'NO' | 'POSSIBLE'\n"
        "- sanctions_hit: 'YES' | 'NO'\n"
        "- adverse_media: 'YES' | 'NO'\n"
        "- risk_level: 'HIGH' | 'MEDIUM' | 'LOW'\n"
        "- summary: short 1-2 sentence summary in Thai or English explaining findings\n"
        "- sources: list of up to 2 source URLs if any risk is found, else empty list []"
    )
    user_prompt = (
        f"Screen this individual for AML/KYC compliance:\n"
        f"Name: {name}\n"
        f"Organization: {organization}\n"
        f"Check for: (1) Politically Exposed Person (PEP) status, "
        f"(2) International/Thai Sanctions (OFAC, UN, EU, AMLO), "
        f"(3) Adverse media in the past 5 years (money laundering, fraud, bribery, regulatory fines)."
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
            "name": name,
            "pep_status": "POSSIBLE",
            "sanctions_hit": "NO",
            "adverse_media": "NO",
            "risk_level": "MEDIUM",
            "summary": f"ไม่สามารถแปลง JSON ได้ กรุณาตรวจด้วยตนเอง: {raw_text[:150]}",
            "sources": [],
        }

    usage = getattr(resp, "usage_metadata", None) or {}
    parsed["tokens"] = usage.get("total_tokens", 0)
    parsed["latency_sec"] = latency
    return parsed


def screen_bod_list(names: List[str], organization: str, max_workers: int = 3) -> List[Dict[str, Any]]:
    """รันคัดกรองกรรมการหลายคนพร้อมกันแบบ Parallel"""
    if not names:
        return []
    with ThreadPoolExecutor(max_workers=max_workers) as executor:
        futures = [executor.submit(screen_single_person, n, organization) for n in names]
        return [f.result() for f in futures]


if __name__ == "__main__":
    print("🚀 ทดสอบคัดกรองกรรมการรายบุคคลแบบ Parallel (ใช้ perplexity/sonar)...")
    sample_bod = [
        "Kattiya Indaravijaya",
        "Kobkarn Wattanavrangkul",
    ]
    results = screen_bod_list(sample_bod, organization="Kasikornbank (KBANK)")
    print(json.dumps(results, indent=2, ensure_ascii=False))