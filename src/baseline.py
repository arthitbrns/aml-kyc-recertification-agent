import json
import os
import time
from typing import Dict, Any
import fitz
from langchain_core.messages import HumanMessage, SystemMessage

from src.nodes import get_llm, _extract_token_usage

COST_PER_1M_INPUT = 0.15
COST_PER_1M_OUTPUT = 0.60


def run_baseline(pdf_path: str, max_pages: int = 15) -> Dict[str, Any]:
    """
    Baseline แบบง่าย: อ่านข้อความ 15 หน้าแรกแล้วถาม LLM รอบเดียว
    ไม่มี Keyword Filtering, ไม่มี Grounding Quote, ไม่มี Vision และไม่มี Python Validator
    """
    t0 = time.time()
    doc = fitz.open(pdf_path)
    raw_text = "\n".join(doc[i].get_text("text") or "" for i in range(min(max_pages, len(doc))))
    doc.close()

    llm = get_llm(temperature=0.0)
    system_prompt = (
        "Extract the following KYC fields from the bank annual report text and return ONLY a valid JSON object "
        "with these exact keys: legal_name, country_of_incorporation, primary_regulator, aml_policy, "
        "sanctions_compliance, fatf_or_wolfsberg, key_executives. "
        "If not found, set value to 'Not Found'. Do not include markdown code fences."
    )

    response = llm.invoke([
        SystemMessage(content=system_prompt),
        HumanMessage(content=raw_text[:45000]),
    ])
    latency = time.time() - t0
    tokens = _extract_token_usage(response)
    cost_usd = (
        (tokens["input_tokens"] / 1_000_000 * COST_PER_1M_INPUT)
        + (tokens["output_tokens"] / 1_000_000 * COST_PER_1M_OUTPUT)
    )

    # แปลงข้อความเป็น JSON (ถ้า LLM ตอบผิดฟอร์แมตจะถือว่า parse พัง)
    raw_content = response.content.strip().replace("```json", "").replace("```", "").strip()
    try:
        parsed_answers = json.loads(raw_content)
        schema_valid = True
    except json.JSONDecodeError:
        parsed_answers = {}
        schema_valid = False

    return {
        "answers": parsed_answers,
        "schema_valid": schema_valid,
        "tokens": tokens,
        "latency_sec": round(latency, 2),
        "cost_usd": round(cost_usd, 5),
    }


if __name__ == "__main__":
    sample_pdf = os.path.join("data", "sample_pdfs", "KBANK 56-1 One Report.pdf")
    print("🚀 กำลังรัน Baseline...")
    res = run_baseline(sample_pdf)
    print(json.dumps(res, indent=2, ensure_ascii=False))