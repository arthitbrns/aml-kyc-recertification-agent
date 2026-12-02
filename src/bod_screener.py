import json
import os
import time
from concurrent.futures import ThreadPoolExecutor
from typing import Dict, Any, List
import fitz  # PyMuPDF
from dotenv import load_dotenv
from langchain_openai import ChatOpenAI
from langchain_core.messages import HumanMessage, SystemMessage

load_dotenv()

WEB_SEARCH_MODEL = "perplexity/sonar"
EXTRACT_MODEL = "openai/gpt-4o-mini"


def _get_llm(model_name: str, max_tokens: int = 600) -> ChatOpenAI:
    api_key = os.getenv("OPENROUTER_API_KEY")
    if not api_key:
        raise ValueError("ไม่พบ OPENROUTER_API_KEY ในไฟล์ .env")
    return ChatOpenAI(
        model=model_name,
        temperature=0.0,
        max_tokens=max_tokens,
        api_key=api_key,
        base_url="https://openrouter.ai/api/v1",
    )


def extract_bod_names_from_pdf(pdf_path: str, max_pages: int = 3) -> Dict[str, Any]:
    """
    ค้นหาหน้า Board of Directors ใน PDF ด้วย PyMuPDF
    แล้วใช้ gpt-4o-mini สกัดรายชื่อกรรมการทั้งหมดออกมาเป็น List
    """
    t0 = time.time()
    doc = fitz.open(pdf_path)
    scored_pages = []

    for i, page in enumerate(doc):
        text = page.get_text("text") or ""
        low = text.lower()
        score = 0
        if "information on the board of directors" in low or "composition of the board of directors" in low:
            score += 6
        if "board of directors" in low or "คณะกรรมการธนาคาร" in low or "รายชื่อคณะกรรมการ" in low:
            score += 3
        if "independent director" in low or "กรรมการอิสระ" in low:
            score += 2
        if "chairman of the board" in low or "ประธานกรรมการ" in low:
            score += 2
        if "executive director" in low or "กรรมการผู้จัดการ" in low:
            score += 1
        if score >= 5:
            scored_pages.append((score, i + 1, text))

    doc.close()
    scored_pages.sort(key=lambda x: x[0], reverse=True)
    top_pages = scored_pages[:max_pages]

    if not top_pages:
        return {"names": [], "pages": [], "tokens": 0, "latency_sec": round(time.time() - t0, 2)}

    selected_page_nums = [p[1] for p in top_pages]
    combined_text = "\n\n".join(f"--- PAGE {p[1]} ---\n{p[2][:6000]}" for p in top_pages)

    llm = _get_llm(EXTRACT_MODEL, max_tokens=900)
    system_prompt = (
        "You are an AML/KYC data extraction assistant. "
        "Extract ALL Board of Directors and Senior Executive names from the provided Annual Report pages. "
        "Return ONLY a valid JSON object (no markdown fences) with a single key 'names' containing a list of strings. "
        "Remove honorifics/prefixes (e.g., Mr., Mrs., Ms., Dr., Police General, นาย, นาง, นางสาว) "
        "and remove footnote symbols (*, **, 1/, etc.) so each name is clean and ready for web screening. "
        "Do not duplicate names."
    )
    user_prompt = f"Extract all Board of Directors names from these pages:\n\n{combined_text}"

    resp = llm.invoke([
        SystemMessage(content=system_prompt),
        HumanMessage(content=user_prompt),
    ])
    raw = resp.content.strip().replace("```json", "").replace("```", "").strip()

    try:
        parsed = json.loads(raw)
        names = [n.strip() for n in parsed.get("names", []) if isinstance(n, str) and n.strip()]
    except json.JSONDecodeError:
        names = []

    usage = getattr(resp, "usage_metadata", None) or {}
    return {
        "names": names,
        "pages": selected_page_nums,
        "tokens": usage.get("total_tokens", 0),
        "latency_sec": round(time.time() - t0, 2),
    }


def screen_single_person(name: str, organization: str) -> Dict[str, Any]:
    """คัดกรองกรรมการ 1 คน: เช็ก PEP, Sanctions, Adverse Media จากเว็บจริง"""
    llm = _get_llm(WEB_SEARCH_MODEL, max_tokens=600)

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
    sample_pdf = os.path.join("data", "sample_pdfs", "BBL 56-1 One Report.pdf")
    if os.path.exists(sample_pdf):
        print("🚀 ทดสอบดึงรายชื่อ Board of Directors จาก BBL 56-1 One Report.pdf...")
        extracted = extract_bod_names_from_pdf(sample_pdf)
        print(f"พบ {len(extracted['names'])} รายชื่อ จากหน้า {extracted['pages']} (ใช้เวลา {extracted['latency_sec']}s, {extracted['tokens']} tokens):")
        for idx, n in enumerate(extracted["names"], 1):
            print(f"  {idx}. {n}")