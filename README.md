# 🏦 Institutional AML/KYC Recertification Agent

A Document Intelligence Solution built with **LangGraph**, **Pydantic**, **PyMuPDF**, **Vision LLM (OpenRouter)**, and **Streamlit** to automate Annual AML/KYC Recertification for Financial Institutions (Correspondent Banking).

## 1. Problem & Measurable Goals (A1)
- **Pain Point:** Relationship Managers (RMs) spend 2–4 hours manually reviewing 100–300 page Annual Reports / 56-1 One Reports and shareholding charts per counterparty bank to complete AML/KYC checklists.
- **Goals:** Reduce initial extraction time to `< 3 minutes/bank`, enforce strict citation grounding (`quote` + `page_number`), and route uncertain fields to Human-in-the-Loop (HITL) approval.

## 2. System Architecture (A2 & A3)
Uses a **Hybrid LangGraph Workflow** instead of pure Regex (too brittle), single-shot full PDF prompting (context/cost limits), or unconstrained ReAct agents (hard to audit):
1. **Ingest & Filter (`PyMuPDF`):** Filters 180+ page PDFs down to top relevant AML/KYC pages and renders Shareholding/Org Chart pages to Base64 images.
2. **Parallel Extraction (`LangGraph`):** Runs `aml_reader` (Text + Pydantic `found -> quote -> answer`, `temp=0`) and `ubo_vision` (Multimodal Vision LLM) concurrently.
3. **Deterministic Validation (`Python`):** Verifies verbatim quotes against source PDF text (Grounding Check) and computes `UBO >= 25%` using deterministic Python rules.
4. **Retry & Human-in-the-Loop (`InMemorySaver`):** Retries up to 2 times on quote mismatch, flags unresolved fields as `NEEDS_REVIEW`, and pauses (`interrupt_before=["generate_report"]`) for RM review/approval in Streamlit before exporting JSON/Excel.

## 3. Evaluation Results: Baseline vs. LangGraph Agent (A4 & A6)
Evaluated on 3 public Thai bank 56-1 One Reports (`BBL`, `KBANK`, `SCBX`):

| Document | System | Precision | Recall | F1 | Grounding Verified | Latency | Cost (USD) |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| BBL 56-1 | Baseline (Single LLM) | 1.000 | 0.714 | 0.833 | 0.0% | 4.06s | $0.00078 |
| BBL 56-1 | **LangGraph Hybrid Agent** | 0.800 | 0.667 | 0.727 | **100.0%** | 4.60s | $0.01447 |
| KBANK 56-1 | Baseline (Single LLM) | 1.000 | 0.571 | 0.727 | 0.0% | 2.86s | $0.00164 |
| KBANK 56-1 | **LangGraph Hybrid Agent** | 0.000 | 0.000 | 0.000 | 0.0% | 5.18s | $0.01517 |
| SCBX 56-1 | Baseline (Single LLM) | 1.000 | 0.286 | 0.444 | 0.0% | 4.39s | $0.00077 |
| SCBX 56-1 | **LangGraph Hybrid Agent** | 0.500 | 0.400 | 0.444 | **75.0%** | 6.56s | $0.01659 |

- **Total Evaluation Cost (3 Banks):** `$0.04623` for LangGraph Agent (~$0.015/bank).
- **Failure Modes Observed (A5):**
  1. *Keyword Filter Recall Drop (KBANK):* Bilingual/Thai layout caused key profile pages to be missed by English-heavy filters; system safely flagged fields as `NEEDS_REVIEW` rather than hallucinating.
  2. *Vision Metric Confusion:* Vision LLM misread `"Total Shareholder Return (TSR): 32.28%"` as a shareholder stake, demonstrating why deterministic checks + HITL RM review are mandatory in banking compliance.

## 4. Quickstart
```bash
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
cp .env.example .env  # Add your OPENROUTER_API_KEY
streamlit run app.py