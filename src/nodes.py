import os
import time
from typing import Dict, Any, List
from dotenv import load_dotenv
from langchain_openai import ChatOpenAI
from langchain_core.messages import HumanMessage, SystemMessage

from src.schemas import AMLFindings, UBOFindings

load_dotenv()

# ใช้โมเดลที่รองรับทั้ง Structured Output และ Vision บน OpenRouter (ราคาถูกและแม่นยำ)
DEFAULT_MODEL = "openai/gpt-4o-mini"


def get_llm(model: str = DEFAULT_MODEL, temperature: float = 0.0) -> ChatOpenAI:
    """สร้างตัวเชื่อมต่อ LLM ผ่าน OpenRouter"""
    api_key = os.getenv("OPENROUTER_API_KEY")
    if not api_key:
        raise ValueError("ไม่พบ OPENROUTER_API_KEY ในไฟล์ .env")

    return ChatOpenAI(
        model=model,
        temperature=temperature,
        max_tokens=2048,  # จำกัดเพดาน Output Token ไม่ให้ OpenRouter กันวงเงินเกินจริง
        api_key=api_key,
        base_url="https://openrouter.ai/api/v1",
    )


def _extract_token_usage(raw_response: Any) -> Dict[str, int]:
    """ดึงจำนวน Input/Output Tokens จาก Response เพื่อนำไปคิดต้นทุน (Rubric A6)"""
    usage = getattr(raw_response, "usage_metadata", None) or {}
    return {
        "input_tokens": usage.get("input_tokens", 0),
        "output_tokens": usage.get("output_tokens", 0),
        "total_tokens": usage.get("total_tokens", 0),
    }


def run_aml_reader(aml_text: str, retry_feedback: str = "") -> Dict[str, Any]:
    """Node 2A: สกัดข้อมูล AML/KYC และ Sanctions จากข้อความ PDF"""
    llm = get_llm(temperature=0.0).with_structured_output(AMLFindings, include_raw=True)

    system_prompt = (
        "You are an expert Corporate Banking AML/KYC Compliance Officer. "
        "Extract the required fields strictly from the provided document text. "
        "RULES:\n"
        "1. For every field, first determine if it is explicitly found (found=True/False).\n"
        "2. Copy a short, exact verbatim quote from the text into 'quote' (must appear word-for-word in the document).\n"
        "3. Provide the page_number from the '--- Page X ---' markers.\n"
        "4. If not found, set found=False, quote='', answer='Not Found'. NEVER fabricate information."
    )

    user_prompt = f"Document Text:\n{aml_text[:60000]}"
    if retry_feedback:
        user_prompt += f"\n\n[PREVIOUS VALIDATION ERRORS - PLEASE FIX]:\n{retry_feedback}"

    t0 = time.time()
    result = llm.invoke([
        SystemMessage(content=system_prompt),
        HumanMessage(content=user_prompt),
    ])
    latency = time.time() - t0

    parsed: AMLFindings = result["parsed"]
    tokens = _extract_token_usage(result["raw"])

    return {
        "aml_findings": parsed.model_dump(),
        "tokens": tokens,
        "latency": latency,
    }


def run_ubo_vision(ubo_text: str, ubo_images_b64: List[str]) -> Dict[str, Any]:
    """Node 2B: อ่านโครงสร้างผู้ถือหุ้น/Org Chart จากทั้งรูปภาพ (Vision) และข้อความ"""
    llm = get_llm(temperature=0.0).with_structured_output(UBOFindings, include_raw=True)

    content_blocks: List[Dict[str, Any]] = [
        {
            "type": "text",
            "text": (
                "You are an AML/KYC Analyst. Extract all major shareholders and their shareholding percentages "
                "from the attached shareholding/org chart page images and text below. "
                "Only extract shareholders explicitly shown. Return share_percentage as a float (e.g., 15.5).\n\n"
                f"Extracted Page Text (for reference):\n{ubo_text[:15000]}"
            ),
        }
    ]

    for img_b64 in ubo_images_b64[:2]:
        content_blocks.append({
            "type": "image_url",
            "image_url": {"url": f"data:image/png;base64,{img_b64}"},
        })

    t0 = time.time()
    result = llm.invoke([HumanMessage(content=content_blocks)])
    latency = time.time() - t0

    parsed: UBOFindings = result["parsed"]
    tokens = _extract_token_usage(result["raw"])

    return {
        "ubo_findings": parsed.model_dump(),
        "tokens": tokens,
        "latency": latency,
    }


def verify_and_validate(
    aml_findings: Dict[str, Any],
    ubo_findings: Dict[str, Any],
    original_aml_text: str
) -> Dict[str, Any]:
    """
    Node 3: Deterministic Python Validator (ไม่ใช้ LLM)
    1) Grounding Check: ตรวจว่า quote ที่ AI อ้างอิง มีอยู่จริงในข้อความ PDF หรือไม่
    2) UBO Rule Check: คำนวณสัดส่วนหุ้น >= 25% ด้วยโค้ด Python
    """
    normalized_doc = " ".join(original_aml_text.lower().split())
    validation_errors: List[str] = []
    needs_review_fields: List[str] = []
    verified_aml: Dict[str, Any] = {}

    # 1) Grounding Check สำหรับทุกฟิลด์ใน AMLFindings
    for field_name, data in aml_findings.items():
        found = data.get("found", False)
        quote = (data.get("quote") or "").strip()
        norm_quote = " ".join(quote.lower().split())

        if not found:
            data["verification_status"] = "NEEDS_REVIEW (Not Found)"
            needs_review_fields.append(field_name)
        elif norm_quote and norm_quote in normalized_doc:
            data["verification_status"] = "VERIFIED"
        else:
            data["verification_status"] = "HALLUCINATION_RISK (Quote Mismatch)"
            validation_errors.append(
                f"Field '{field_name}': quote '{quote[:60]}...' not found verbatim in document."
            )
            needs_review_fields.append(field_name)

        verified_aml[field_name] = data

    # 2) UBO >= 25% Rule Check ด้วยโค้ด Python
    ubo_over_25: List[Dict[str, Any]] = []
    for sh in ubo_findings.get("shareholders", []):
        pct = sh.get("share_percentage")
        is_ubo = (pct is not None and pct >= 25.0)
        sh["is_ubo_over_25"] = is_ubo
        if is_ubo:
            ubo_over_25.append(sh)

    if not ubo_findings.get("shareholders"):
        needs_review_fields.append("ubo_shareholders")

    return {
        "verified_aml": verified_aml,
        "ubo_over_25": ubo_over_25,
        "validation_errors": validation_errors,
        "needs_review_fields": list(set(needs_review_fields)),
    }


if __name__ == "__main__":
    import json
    from src.pdf_parser import parse_kyc_pdf

    sample_pdf = os.path.join("data", "sample_pdfs", "KBANK 56-1 One Report.pdf")
    print("1. กำลังอ่านและคัดกรอง PDF...")
    parsed_pdf = parse_kyc_pdf(sample_pdf)

    print("2. กำลังรัน AML Reader Node (OpenRouter API)...")
    aml_res = run_aml_reader(parsed_pdf["aml_text"])

    print("3. กำลังรัน UBO Vision Node (Vision LLM)...")
    ubo_res = run_ubo_vision(parsed_pdf["ubo_text"], parsed_pdf["ubo_images_b64"])

    print("4. กำลังรัน Python Validator (Grounding + UBO >= 25%)...")
    val_res = verify_and_validate(
        aml_res["aml_findings"],
        ubo_res["ubo_findings"],
        parsed_pdf["aml_text"]
    )

    print("\n================ ผลลัพธ์ AML/KYC ================")
    print(json.dumps(val_res["verified_aml"], indent=2, ensure_ascii=False))
    print("\n================ ผู้ถือหุ้น UBO >= 25% ================")
    print(json.dumps(val_res["ubo_over_25"], indent=2, ensure_ascii=False))
    print(f"\n⚠️ ฟิลด์ที่ต้องให้ RM ตรวจ (needs_review): {val_res['needs_review_fields']}")
    total_tok = aml_res["tokens"]["total_tokens"] + ubo_res["tokens"]["total_tokens"]
    print(f"📊 Total Tokens: {total_tok:,} | Latency: {aml_res['latency'] + ubo_res['latency']:.2f}s")