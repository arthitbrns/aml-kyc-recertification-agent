# 🏦 Institutional AML/KYC Recertification Agent

An Enterprise Document Intelligence & Compliance Suite built with **LangGraph**, **Pydantic**, **PyMuPDF**, **Vision LLM (`gpt-4o-mini`)**, **Web Search LLM (`perplexity/sonar`)**, and **Streamlit** to automate Annual AML/KYC Recertification for Financial Institutions (Correspondent Banking).

## 1. Problem & Measurable Goals (A1)
* **Pain Point:** Relationship Managers (RMs) spend 2–4 hours manually reviewing 100–300+ page Annual Reports / 56-1 One Reports, shareholding charts, Board of Directors lists, and external regulatory/adverse media records per counterparty bank.
* **Goals:** Reduce initial extraction time to `< 3 minutes/bank`, enforce strict citation grounding (`quote` + `page_number`), control core extraction cost at `~$0.015/bank`, and enforce Human-in-the-Loop (HITL) sign-off with an Audit Trail.

## 2. System Architecture (A2 & A3)
Uses a **Hybrid LangGraph Workflow** instead of pure Regex (brittle), single-shot full PDF prompting (context/cost limits), or unconstrained ReAct agents (hard to audit):

### Phase 1: Core Extraction & Guardrails
1. **Ingest & Filter (`PyMuPDF`):** Filters 200+ page PDFs down to top relevant AML/KYC pages and renders Shareholding/Org Chart pages to Base64 images.
2. **Parallel Extraction (`LangGraph`):** Runs `aml_reader` (Text + Pydantic `found -> quote -> answer`, `temp=0`) and `ubo_vision` (Multimodal Vision LLM) concurrently.
3. **Deterministic Validation (`Python`):** Verifies verbatim quotes against source PDF text (Grounding Check), computes `UBO >= 25%`, and checks **FATF Black/Grey List** jurisdiction risk.
4. **Retry & Human-in-the-Loop (`InMemorySaver`):** Retries up to 2 times on quote mismatch, flags unresolved fields as `NEEDS_REVIEW`, and pauses (`interrupt_before=["generate_report"]`) for RM review/approval in Streamlit.

### Phase 2: Enterprise FI Compliance Suite
* **Auto-Extract & Parallel BoD Screening (`src/bod_screener.py`):** Automatically extracts all Board of Directors names from the PDF using `PyMuPDF` + `gpt-4o-mini`, allowing the RM to select specific individuals for on-demand parallel PEP, Sanctions, and Adverse Media screening via `perplexity/sonar`.
* **Regulatory Enforcement & Watchlist (`src/enforcement.py`):** 3-year lookback for AML/CFT fines or consent orders with 4 residual risk dimensions (Internal Control Gaps, Heightened Scrutiny, Ongoing Litigation, Reputational Impact).
* **Multi-Tier UBO & Listed Exemption (`src/ubo_analyzer.py`):** Detects Listed Entity UBO Exemption and calculates multi-tier indirect ownership stakes (`>= 25%`).
* **Risk Rating Engine, Audit Trail & Reporting (`src/risk_engine.py`, `app.py`):** Real-time Overall Risk Rating (`LOW` / `MEDIUM` / `HIGH` / `WATCHLIST`), 4-tab executive Streamlit UI, RM Sign-off with Timestamp/Remarks, Executive Summary Memo, and export to **JSON** & **5-sheet Excel (`.xlsx`)**.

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

* **Total Evaluation Cost (3 Banks):** `$0.04623` for LangGraph Agent (`~$0.0154/bank`).
* **Failure Modes Observed (A5):**
  1. *Keyword Filter Recall Drop (KBANK):* Bilingual/Thai layout caused key profile pages to be missed by English-heavy filters; system safely flagged fields as `NEEDS_REVIEW` rather than hallucinating.
  2. *Vision Metric Confusion:* Vision LLM misread `"Total Shareholder Return (TSR): 32.28%"` as a shareholder stake, demonstrating why deterministic checks + side-by-side PDF image review + HITL RM approval are mandatory in banking compliance.

## 4. Quickstart
```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
cp .env.example .env  # Add your OPENROUTER_API_KEY
streamlit run app.py