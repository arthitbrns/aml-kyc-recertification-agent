# 🏦 Institutional AML/KYC Recertification Agent

An Enterprise Document Intelligence & Compliance Suite built with **LangGraph**, **Pydantic**, **PyMuPDF**, **Vision LLM (`gpt-4o-mini`)**, **Web Search LLM (`perplexity/sonar`)**, and **Streamlit** to automate Annual AML/KYC Recertification for Financial Institutions (Correspondent Banking).

> **Author:** Arthit Buranasing  
> **Demo Video:** *https://www.youtube.com/watch?v=Y0CWCxRnadU*

---

## 1. Problem & Measurable Goals
* **Pain Point:** Relationship Managers (RMs) spend **2–4 hours per counterparty bank** manually reviewing 100–300+ page Annual Reports / 56-1 One Reports, shareholding charts, Board of Directors lists (15–20+ directors), and external regulatory/adverse media records.
* **Measurable Goals:**
  * Reduce initial document extraction time to **`< 3 minutes/bank`**.
  * Enforce strict **citation grounding** (`verbatim quote` + `page_number`) to prevent compliance hallucinations.
  * Automate Board of Directors extraction (`< $0.0005/bank`) while controlling core extraction cost at **`~$0.015/bank`**.
  * Enforce **Human-in-the-Loop (HITL)** review and Audit Trail sign-off prior to final reporting.

---

## 2. System Architecture & Design Rationale
This project uses a **Hybrid LangGraph Workflow** instead of pure Regex (brittle across varying bank layouts), single-shot full-PDF prompting (high token cost and weak page traceability), or unconstrained ReAct agents (hard to audit in regulated banking workflows).

### Phase 1: Core Extraction & Deterministic Guardrails
1. **Ingest & Filter (`PyMuPDF`):** Filters 200+ page PDFs down to top relevant AML/KYC pages and renders Shareholding/Org Chart pages to Base64 images.
2. **Parallel Extraction (`LangGraph`):** Runs `aml_reader` (Text + Pydantic `found -> quote -> answer`, `temp=0`) and `ubo_vision` (Multimodal Vision LLM) concurrently.
3. **Deterministic Validation (`Python`):** Verifies verbatim quotes against source PDF text (Grounding Check), computes `UBO >= 25%`, and checks **FATF Black/Grey List** jurisdiction risk.
4. **Retry & Human-in-the-Loop (`InMemorySaver`):** Retries up to 2 times on quote mismatch, flags unresolved fields as `NEEDS_REVIEW`, and pauses (`interrupt_before=["generate_report"]`) for RM review/approval in Streamlit.

### Phase 2: Enterprise FI Compliance Suite
* **Auto-Extract & Parallel BoD Screening (`src/bod_screener.py`):** Automatically extracts all Board of Directors names from the PDF using `PyMuPDF` + `gpt-4o-mini` (e.g., 20 directors from BBL pages 125, 129, 130), allowing the RM to edit the list and run on-demand parallel PEP, Sanctions, and Adverse Media screening via `perplexity/sonar`.
* **Regulatory Enforcement & Watchlist (`src/enforcement.py`):** 3-year lookback for AML/CFT fines or consent orders across 4 residual risk dimensions (*Internal Control Gaps, Heightened Scrutiny, Ongoing Litigation, Reputational Impact*).
* **Multi-Tier UBO & Listed Exemption (`src/ubo_analyzer.py`):** Detects Listed Entity UBO Exemption and calculates multi-tier indirect ownership stakes (`>= 25%`).
* **Risk Rating Engine, Audit Trail & Reporting (`src/risk_engine.py`, `app.py`):** Real-time Overall Risk Rating (`LOW` / `MEDIUM` / `HIGH` / `WATCHLIST`), 4-tab executive Streamlit UI, RM Sign-off with Timestamp/Remarks, Executive Summary Memo, and export to **JSON** & **5-sheet Excel (`.xlsx`)**.

---

## 3. Evaluation Results: Baseline vs. LangGraph Agent
Evaluated on 3 public Thai bank 56-1 One Reports (`BBL`, `KBANK`, `SCBX`) using `eval/evaluate.py`:

| Document | System | Precision | Recall | F1 | Grounding Verified | Latency | Cost (USD) |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| BBL 56-1 | Baseline (Single LLM) | 1.000 | 0.714 | 0.833 | 0.0% | 4.06s | $0.00078 |
| BBL 56-1 | **LangGraph Hybrid Agent** | 0.800 | 0.667 | 0.727 | **100.0%** | 4.60s | $0.01447 |
| KBANK 56-1 | Baseline (Single LLM) | 1.000 | 0.571 | 0.727 | 0.0% | 2.86s | $0.00164 |
| KBANK 56-1 | **LangGraph Hybrid Agent** | 0.000 | 0.000 | 0.000 | 0.0% | 5.18s | $0.01517 |
| SCBX 56-1 | Baseline (Single LLM) | 1.000 | 0.286 | 0.444 | 0.0% | 4.39s | $0.00077 |
| SCBX 56-1 | **LangGraph Hybrid Agent** | 0.500 | 0.400 | 0.444 | **75.0%** | 6.56s | $0.01659 |

* **Key Takeaway:** While the Baseline achieved higher average F1 (`0.668` vs. `0.390`) by reading the first 15 pages, it produced **`0.0%` verified grounding**, making it unsuitable for banking audits. The LangGraph Agent enforces verbatim source verification (`100.0%` on BBL, `75.0%` on SCBX).

---

## 4. Guardrails, Failure Modes & Limitations
* **Deterministic Guardrails:**
  * Verbatim quote verification against raw PDF text with bounded auto-retry (`max 2 loops`).
  * Python-enforced `UBO >= 25%`, Listed Entity Exemption, FATF Jurisdiction checks, and Overall Risk Rating logic.
  * Mandatory HITL checkpoint (`interrupt_before=["generate_report"]`) with RM identity, remarks, and timestamp logging.
* **Observed Failure Modes:**
  1. *Keyword Filter Recall Drop (`KBANK`):* Bilingual/Thai layout caused key profile pages to be missed by English-heavy keyword filters (`FN = 7`); the guardrail safely flagged fields as `NEEDS_REVIEW` rather than hallucinating.
  2. *Vision Metric Confusion:* Vision LLM misread `"Total Shareholder Return (TSR): 32.28%"` as a shareholder stake during testing, reinforcing why side-by-side source PDF image review and HITL approval are mandatory.
* **Current Limitations:** External screening relies on public web search (`perplexity/sonar`) rather than licensed institutional databases (e.g., World-Check / Dow Jones), and nested/shell bank detection remains foundational.

---

## 5. Cost, Latency & Production Roadmap
* **Cost & Latency:**
  * Core LangGraph Evaluation (3 banks): **`$0.04623` total** (`~$0.0154/bank`), average latency **`5.45s`**.
  * Auto-Extract BoD (`gpt-4o-mini`): `~1–2s`, `< $0.0005/bank`.
  * External Web Screening (`perplexity/sonar`): `~3.7–4.9s/request`, triggered **on-demand** by the RM to control API spend.
* **Production Roadmap:** Wolfsberg CBDDQ Auto-Parser, Official Watchlist API integration (LSEG World-Check / Dow Jones / OFAC), Year-over-Year (YoY) Change Detection, and PostgreSQL persistence with Maker-Checker access control.

---

## 6. Repository Structure & Quickstart

```text
├── app.py                  # 4-Tab Streamlit Executive Dashboard & Excel/JSON Exporter
├── src/
│   ├── graph.py            # LangGraph state machine & HITL checkpointing
│   ├── nodes.py            # Ingest, AML reader, UBO vision, validator, report nodes
│   ├── bod_screener.py     # Auto-BoD PDF extraction + parallel Perplexity screening
│   ├── enforcement.py      # 3-year regulatory enforcement & 4 residual risk dimensions
│   ├── ubo_analyzer.py     # Listed Entity Exemption & Multi-Tier Indirect UBO calculator
│   ├── risk_engine.py      # Overall Risk Rating engine & Executive Memo generator
│   └── baseline.py         # Single-LLM baseline for evaluation comparison
├── eval/
│   ├── evaluate.py         # Precision/Recall/F1, Grounding, Cost & Latency benchmark
│   └── eval_results.csv    # Recorded benchmark results (BBL, KBANK, SCBX)
└── data/
    └── sample_pdfs/        # Public Thai bank 56-1 One Reports
```

```powershell
# 1. Setup environment
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
cp .env.example .env  # Add your OPENROUTER_API_KEY

# 2. Launch Streamlit app
streamlit run app.py

# 3. (Optional) Run evaluation benchmark
python -m eval.evaluate
```