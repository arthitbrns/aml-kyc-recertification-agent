import json
import os
import uuid
import pandas as pd

from src.baseline import run_baseline
from src.graph import build_kyc_graph


def _is_match(predicted: str, expected_keywords: list) -> bool:
    """ตรวจว่าคำตอบที่ AI สกัดได้มีคีย์เวิร์ดเฉลยปรากฏอยู่หรือไม่"""
    if not predicted or predicted.strip().lower() == "not found":
        return False
    pred_lower = predicted.lower()
    return any(kw.lower() in pred_lower for kw in expected_keywords)


def _score_predictions(pred_map: dict, ground_truth: dict) -> dict:
    """คำนวณ Precision, Recall, F1-Score จากชุดคำตอบ"""
    tp = fp = fn = 0
    for field, expected_kws in ground_truth.items():
        pred_val = str(pred_map.get(field, "Not Found")).strip()
        is_not_found = (pred_val.lower() in ["", "not found", "none"])

        if not is_not_found:
            if _is_match(pred_val, expected_kws):
                tp += 1
            else:
                fp += 1
        else:
            fn += 1

    precision = tp / (tp + fp) if (tp + fp) > 0 else 0.0
    recall = tp / (tp + fn) if (tp + fn) > 0 else 0.0
    f1 = (2 * precision * recall / (precision + recall)) if (precision + recall) > 0 else 0.0
    return {
        "TP": tp,
        "FP": fp,
        "FN": fn,
        "Precision": round(precision, 3),
        "Recall": round(recall, 3),
        "F1": round(f1, 3),
    }


def main():
    golden_path = os.path.join("data", "golden_dataset.json")
    with open(golden_path, "r", encoding="utf-8") as f:
        golden_data = json.load(f)

    graph = build_kyc_graph()
    rows = []

    for filename, gt_fields in golden_data.items():
        pdf_path = os.path.join("data", "sample_pdfs", filename)
        if not os.path.exists(pdf_path):
            print(f"⚠️ ข้ามไฟล์ {filename} (ไม่พบใน data/sample_pdfs/)")
            continue

        print(f"\n================ กำลังประเมินผล: {filename} ================")

        # 1) รัน Baseline
        print("▶ 1. รัน Baseline (Single-shot LLM)...")
        base_res = run_baseline(pdf_path)
        base_scores = _score_predictions(base_res["answers"], gt_fields)
        rows.append({
            "Document": filename,
            "System": "Baseline (Single LLM)",
            **base_scores,
            "Grounding_Verified_%": 0.0,  # Baseline ไม่มี Quote Grounding
            "Latency_sec": base_res["latency_sec"],
            "Tokens": base_res["tokens"]["total_tokens"],
            "Cost_USD": base_res["cost_usd"],
        })

        # 2) รัน LangGraph Hybrid Agent (Auto-Approve HITL สำหรับ Batch Eval)
        print("▶ 2. รัน LangGraph Hybrid Agent (Parallel + Grounding + Validator)...")
        config = {"configurable": {"thread_id": f"eval-{uuid.uuid4().hex[:8]}"}}
        graph.invoke({"pdf_path": pdf_path}, config=config)
        final_state = graph.invoke(None, config=config)
        rep = final_state["final_report"]

        # ดึงคำตอบ (ใช้ answer + quote รวมกันเผื่อโมเดลใส่ชื่อเต็มไว้ใน quote)
        agent_pred = {}
        verified_count = 0
        total_found = 0
        for field, info in rep["aml_findings"].items():
            combined = f"{info.get('answer', '')} {info.get('quote', '')}".strip()
            agent_pred[field] = combined if info.get("found") else "Not Found"
            if info.get("found"):
                total_found += 1
                if info.get("verification_status") == "VERIFIED":
                    verified_count += 1

        grounding_pct = round((verified_count / total_found * 100), 1) if total_found > 0 else 0.0
        agent_scores = _score_predictions(agent_pred, gt_fields)
        met = rep["metrics"]
        rows.append({
            "Document": filename,
            "System": "LangGraph Hybrid Agent",
            **agent_scores,
            "Grounding_Verified_%": grounding_pct,
            "Latency_sec": met["total_latency_sec"],
            "Tokens": met["total_tokens"],
            "Cost_USD": met["total_cost_usd"],
        })

    df = pd.DataFrame(rows)
    print("\n📊 ตารางสรุปผลการประเมิน (Baseline vs LangGraph Agent):")
    print(df.to_string(index=False))

    out_csv = os.path.join("eval", "eval_results.csv")
    df.to_csv(out_csv, index=False, encoding="utf-8-sig")
    print(f"\n✅ บันทึกตารางผลลัพธ์ไว้ที่: {out_csv}")


if __name__ == "__main__":
    main()