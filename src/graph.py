import operator
import time
from typing import TypedDict, List, Dict, Any, Annotated
from langgraph.graph import StateGraph, START, END
from langgraph.checkpoint.memory import InMemorySaver

from src.pdf_parser import parse_kyc_pdf
from src.nodes import run_aml_reader, run_ubo_vision, verify_and_validate


# ราคาอ้างอิง gpt-4o-mini บน OpenRouter ($0.15 / 1M input, $0.60 / 1M output)
COST_PER_1M_INPUT = 0.15
COST_PER_1M_OUTPUT = 0.60


class KYCState(TypedDict):
    # Input
    pdf_path: str
    # ข้อมูลจาก Node 1 (PDF Parser)
    total_pages: int
    aml_page_numbers: List[int]
    aml_text: str
    ubo_page_numbers: List[int]
    ubo_text: str
    ubo_images_b64: List[str]
    # ผลลัพธ์จาก Node 2A & 2B (รันขนานกัน)
    aml_findings: Dict[str, Any]
    ubo_findings: Dict[str, Any]
    # ผลลัพธ์จาก Node 3 (Python Validator)
    verified_aml: Dict[str, Any]
    ubo_over_25: List[Dict[str, Any]]
    validation_errors: List[str]
    needs_review_fields: List[str]
    retry_count: int
    # สถานะ Human-in-the-loop & รายงานสุดท้าย
    human_approved: bool
    final_report: Dict[str, Any]
    # สถิติสำหรับ Rubric A6 (ใช้ operator.add เพื่อรวมค่าระหว่าง Parallel Nodes)
    input_tokens: Annotated[int, operator.add]
    output_tokens: Annotated[int, operator.add]
    total_tokens: Annotated[int, operator.add]
    start_time: float
    total_latency_sec: float
    total_cost_usd: float


# ---------------- NODES ----------------

def ingest_node(state: KYCState) -> Dict[str, Any]:
    """Node 1: อ่านและคัดกรองหน้า PDF ด้วย PyMuPDF"""
    parsed = parse_kyc_pdf(state["pdf_path"])
    return {
        "total_pages": parsed["total_pages"],
        "aml_page_numbers": parsed["aml_page_numbers"],
        "aml_text": parsed["aml_text"],
        "ubo_page_numbers": parsed["ubo_page_numbers"],
        "ubo_text": parsed["ubo_text"],
        "ubo_images_b64": parsed["ubo_images_b64"],
        "retry_count": 0,
        "start_time": time.time(),
    }


def aml_reader_node(state: KYCState) -> Dict[str, Any]:
    """Node 2A: สกัดข้อมูล AML/Sanctions (รันขนานกับ Node 2B)"""
    feedback = "\n".join(state.get("validation_errors", []))
    res = run_aml_reader(state["aml_text"], retry_feedback=feedback)
    return {
        "aml_findings": res["aml_findings"],
        "input_tokens": res["tokens"]["input_tokens"],
        "output_tokens": res["tokens"]["output_tokens"],
        "total_tokens": res["tokens"]["total_tokens"],
    }


def ubo_vision_node(state: KYCState) -> Dict[str, Any]:
    """Node 2B: อ่านโครงสร้างผู้ถือหุ้นด้วย Vision LLM (รันขนานกับ Node 2A)"""
    res = run_ubo_vision(state["ubo_text"], state["ubo_images_b64"])
    return {
        "ubo_findings": res["ubo_findings"],
        "input_tokens": res["tokens"]["input_tokens"],
        "output_tokens": res["tokens"]["output_tokens"],
        "total_tokens": res["tokens"]["total_tokens"],
    }


def validate_node(state: KYCState) -> Dict[str, Any]:
    """Node 3: ตรวจสอบ Grounding และกฎ UBO >= 25% ด้วยโค้ด Python"""
    val = verify_and_validate(
        state["aml_findings"],
        state["ubo_findings"],
        state["aml_text"],
    )
    return {
        "verified_aml": val["verified_aml"],
        "ubo_over_25": val["ubo_over_25"],
        "validation_errors": val["validation_errors"],
        "needs_review_fields": val["needs_review_fields"],
        "retry_count": state.get("retry_count", 0) + 1,
    }


def generate_report_node(state: KYCState) -> Dict[str, Any]:
    """Node 4: สร้างรายงานสุดท้ายและสรุปต้นทุน/เวลา (รันหลัง RM กด Approve)"""
    elapsed = time.time() - state["start_time"]
    in_tok = state.get("input_tokens", 0)
    out_tok = state.get("output_tokens", 0)
    cost_usd = (in_tok / 1_000_000 * COST_PER_1M_INPUT) + (out_tok / 1_000_000 * COST_PER_1M_OUTPUT)

    report = {
        "pdf_path": state["pdf_path"],
        "total_pages": state["total_pages"],
        "aml_findings": state["verified_aml"],
        "ubo_shareholders": state["ubo_findings"].get("shareholders", []),
        "ubo_over_25": state["ubo_over_25"],
        "needs_review_fields": state["needs_review_fields"],
        "human_approved": True,
        "metrics": {
            "total_tokens": state.get("total_tokens", 0),
            "total_cost_usd": round(cost_usd, 5),
            "total_latency_sec": round(elapsed, 2),
        },
    }
    return {
        "human_approved": True,
        "total_latency_sec": round(elapsed, 2),
        "total_cost_usd": round(cost_usd, 5),
        "final_report": report,
    }


# ---------------- CONDITIONAL EDGE ----------------

def route_after_validation(state: KYCState) -> str:
    """ถ้ามี Quote Mismatch และยัง Retry ไม่ถึง 2 รอบ ให้วนกลับไปแก้ที่ aml_reader"""
    if state.get("validation_errors") and state.get("retry_count", 0) < 2:
        return "retry_aml"
    return "proceed_to_hitl"


# ---------------- BUILD GRAPH ----------------

def build_kyc_graph():
    builder = StateGraph(KYCState)

    builder.add_node("ingest", ingest_node)
    builder.add_node("aml_reader", aml_reader_node)
    builder.add_node("ubo_vision", ubo_vision_node)
    builder.add_node("validate", validate_node)
    builder.add_node("generate_report", generate_report_node)

    # 1. เริ่มต้น -> Ingest
    builder.add_edge(START, "ingest")

    # 2. แตกออกไปรันขนานกัน (Parallel Execution)
    builder.add_edge("ingest", "aml_reader")
    builder.add_edge("ingest", "ubo_vision")

    # 3. มารวมกันที่ Validate
    builder.add_edge("aml_reader", "validate")
    builder.add_edge("ubo_vision", "validate")

    # 4. เช็กเงื่อนไข Retry หรือไปต่อที่จุดพัก Human-in-the-loop
    builder.add_conditional_edges(
        "validate",
        route_after_validation,
        {
            "retry_aml": "aml_reader",
            "proceed_to_hitl": "generate_report",
        },
    )

    builder.add_edge("generate_report", END)

    # ใส่ Checkpointer และพักก่อนเข้า generate_report เพื่อให้ RM กด Approve
    memory = InMemorySaver()
    return builder.compile(checkpointer=memory, interrupt_before=["generate_report"])


if __name__ == "__main__":
    import os
    graph = build_kyc_graph()
    config = {"configurable": {"thread_id": "test-kbank-01"}}
    pdf_file = os.path.join("data", "sample_pdfs", "KBANK 56-1 One Report.pdf")

    print("🚀 เริ่มรัน LangGraph (Parallel Execution)...")
    # รันรอบแรก: จะหยุดพักก่อนเข้า generate_report
    graph.invoke({"pdf_path": pdf_file}, config=config)

    snapshot = graph.get_state(config)
    print(f"\n🛑 [HUMAN-IN-THE-LOOP] กราฟหยุดพักก่อน Node: {snapshot.next}")
    print(f"⚠️ ฟิลด์ที่ต้องให้ RM ตรวจ: {snapshot.values.get('needs_review_fields')}")
    print(f"📊 Tokens สะสม: {snapshot.values.get('total_tokens'):,}")

    # จำลอง RM กด Approve แล้วสั่งรันต่อจนจบด้วย invoke(None)
    input("\n👉 กด Enter เพื่อจำลองการกด 'Approve' โดย RM...")
    final_state = graph.invoke(None, config=config)
    metrics = final_state["final_report"]["metrics"]
    print(f"\n✅ อนุมัติและออกรายงานเรียบร้อย!")
    print(f"⏱️ Latency รวม (Parallel): {metrics['total_latency_sec']}s | 💰 Cost: ${metrics['total_cost_usd']}")