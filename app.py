import base64
import io
import json
import os
import tempfile
import uuid
from datetime import datetime
import pandas as pd
import streamlit as st

from src.graph import build_kyc_graph
from src.bod_screener import screen_bod_list, extract_bod_names_from_pdf
from src.enforcement import screen_regulatory_enforcement
from src.ubo_analyzer import check_listed_exemption, calculate_indirect_ubo
from src.risk_engine import compute_overall_risk, generate_executive_memo

st.set_page_config(
    page_title="Institutional AML/KYC Recertification Agent",
    page_icon="🏦",
    layout="wide",
    initial_sidebar_state="expanded",
)

# ---------------- CUSTOM LUXURY MINIMALIST CSS ----------------
st.markdown(
    """
    <style>
    @import url('https://fonts.googleapis.com/css2?family=Noto+Sans+Thai:wght@300;400;500;600;700&family=Plus+Jakarta+Sans:wght@400;500;600;700&display=swap');

    html, body, [class*="css"] {
        font-family: 'Plus Jakarta Sans', 'Noto Sans Thai', sans-serif !important;
        color: #0F172A;
    }

    /* พื้นหลังหลักและ Sidebar */
    .stApp {
        background-color: #F8FAFC;
    }
    section[data-testid="stSidebar"] {
        background-color: #FFFFFF;
        border-right: 1px solid #E2E8F0;
    }

    /* ซ่อนเมนูรกๆ และปุ่ม Deploy ของ Streamlit */
    #MainMenu {visibility: hidden;}
    footer {visibility: hidden;}
    .stDeployButton, .stAppDeployButton, [data-testid="stAppDeployButton"] {display: none !important;}
    header[data-testid="stHeader"] {background-color: transparent;}

    /* จัดระยะขอบบนให้กระชับ */
    .block-container {
        padding-top: 2rem !important;
        padding-bottom: 3rem !important;
        max-width: 1280px;
    }

    /* หัวข้อหลักและหัวข้อย่อย (คุมขนาดเท่ากันทั้งเว็บ) */
    .exec-title {
        font-size: 1.75rem;
        font-weight: 700;
        color: #0F172A;
        letter-spacing: -0.02em;
        margin-bottom: 0.25rem;
    }
    .exec-subtitle {
        font-size: 0.92rem;
        color: #64748B;
        margin-bottom: 1.5rem;
    }
    .sec-header {
        font-size: 1.05rem;
        font-weight: 600;
        color: #1E293B;
        margin-top: 0.5rem;
        margin-bottom: 0.75rem;
        padding-bottom: 0.4rem;
        border-bottom: 1px solid #E2E8F0;
    }

    /* การ์ด KPI */
    .kpi-card {
        background: #FFFFFF;
        border: 1px solid #E2E8F0;
        border-radius: 12px;
        padding: 1.1rem 1.25rem;
        box-shadow: 0 1px 2px rgba(15, 23, 42, 0.04);
    }
    .kpi-label {
        font-size: 0.78rem;
        font-weight: 600;
        text-transform: uppercase;
        letter-spacing: 0.04em;
        color: #64748B;
        margin-bottom: 0.35rem;
    }
    .kpi-value {
        font-size: 1.5rem;
        font-weight: 700;
        color: #0F172A;
    }

    /* การ์ดความเสี่ยงค้างคา (หัวข้อหนา เนื้อหาตัวเล็กไม่หนา อ่านสบายตา) */
    .risk-detail-card {
        background: #FFFFFF;
        border: 1px solid #E2E8F0;
        border-radius: 12px;
        padding: 1rem 1.15rem;
        height: 100%;
        box-shadow: 0 1px 2px rgba(15, 23, 42, 0.04);
    }
    .risk-detail-title {
        font-size: 0.86rem;
        font-weight: 700;
        color: #0F172A;
        margin-bottom: 0.45rem;
        padding-bottom: 0.35rem;
        border-bottom: 1px solid #F1F5F9;
    }
    .risk-detail-body {
        font-size: 0.82rem;
        font-weight: 400;
        color: #475569;
        line-height: 1.55;
    }

    /* การ์ดข้อมูลทั่วไป */
    .info-card {
        background: #FFFFFF;
        border: 1px solid #E2E8F0;
        border-radius: 12px;
        padding: 1.15rem 1.25rem;
        height: 100%;
        box-shadow: 0 1px 2px rgba(15, 23, 42, 0.04);
    }
    .info-card-title {
        font-size: 0.82rem;
        font-weight: 600;
        text-transform: uppercase;
        letter-spacing: 0.04em;
        color: #64748B;
        margin-bottom: 0.45rem;
    }
    .info-card-status {
        font-size: 1.05rem;
        font-weight: 700;
        margin-bottom: 0.3rem;
    }
    .info-card-desc {
        font-size: 0.88rem;
        color: #475569;
        line-height: 1.5;
    }

    /* แบนเนอร์ Overall Risk */
    .risk-banner {
        border-radius: 12px;
        padding: 1rem 1.25rem;
        margin-bottom: 1.25rem;
        display: flex;
        align-items: center;
        justify-content: space-between;
        border: 1px solid;
    }
    .risk-low { background: #ECFDF5; border-color: #A7F3D0; color: #065F46; }
    .risk-medium { background: #FFFBEB; border-color: #FDE68A; color: #92400E; }
    .risk-high { background: #FFF7ED; border-color: #FED7AA; color: #9A3412; }
    .risk-watchlist { background: #FEF2F2; border-color: #FECACA; color: #991B1B; }

    /* ปุ่ม Primary สีกรมท่าหรูหรา */
    .stButton > button[kind="primary"] {
        background-color: #0F172A !important;
        color: #FFFFFF !important;
        border: none !important;
        border-radius: 8px !important;
        font-weight: 600 !important;
        padding: 0.55rem 1.1rem !important;
        transition: all 0.15s ease;
    }
    .stButton > button[kind="primary"]:hover {
        background-color: #1E293B !important;
        box-shadow: 0 4px 10px rgba(15, 23, 42, 0.15);
    }
    .stButton > button[kind="secondary"] {
        background-color: #FFFFFF !important;
        color: #0F172A !important;
        border: 1px solid #CBD5E1 !important;
        border-radius: 8px !important;
        font-weight: 500 !important;
    }

    /* แท็บ (Tabs) */
    .stTabs [data-baseweb="tab-list"] {
        gap: 1.5rem;
        border-bottom: 1px solid #E2E8F0;
        margin-bottom: 1.25rem;
    }
    .stTabs [data-baseweb="tab"] {
        font-size: 0.92rem !important;
        font-weight: 600 !important;
        color: #64748B !important;
        padding: 0.6rem 0.2rem !important;
    }
    .stTabs [aria-selected="true"] {
        color: #0F172A !important;
        border-bottom: 2px solid #0F172A !important;
    }
    </style>
    """,
    unsafe_allow_html=True,
)

# ---------------- SESSION STATE ----------------
defaults = {
    "kyc_graph": build_kyc_graph(),
    "thread_id": None,
    "final_report": None,
    "bod_results": [],
    "enforcement_result": None,
    "indirect_ubo_results": [],
    "extracted_bod_names": [],
    "extracted_bod_pages": [],
}
for k, v in defaults.items():
    if k not in st.session_state:
        st.session_state[k] = v

# ---------------- SIDEBAR ----------------
with st.sidebar:
    st.markdown('<div style="font-size:1.05rem;font-weight:700;color:#0F172A;margin-bottom:0.2rem;">Document Intake</div>', unsafe_allow_html=True)
    st.markdown('<div style="font-size:0.82rem;color:#64748B;margin-bottom:1rem;">อัปโหลดหรือเลือกไฟล์ Annual Report (56-1 One Report)</div>', unsafe_allow_html=True)

    uploaded_file = st.file_uploader("อัปโหลดไฟล์ PDF", type=["pdf"])

    sample_dir = os.path.join("data", "sample_pdfs")
    sample_files = [f for f in os.listdir(sample_dir) if f.endswith(".pdf")] if os.path.exists(sample_dir) else []
    selected_sample = st.selectbox("หรือเลือกไฟล์ตัวอย่าง:", ["-- เลือกเอกสาร --"] + sample_files)

    st.markdown("<div style='height:0.5rem'></div>", unsafe_allow_html=True)
    run_btn = st.button("เริ่มตรวจสอบ AML/KYC", type="primary", use_container_width=True)

    st.divider()
    st.markdown(
        '<div style="font-size:0.78rem;color:#94A3B8;line-height:1.5;">'
        '<b>Architecture</b><br>'
        '• LangGraph Parallel Workflow<br>'
        '• Deterministic Python Guardrails<br>'
        '• Perplexity Sonar Web Screening<br>'
        '• Human-in-the-Loop Audit Trail'
        '</div>',
        unsafe_allow_html=True,
    )

# ---------------- HEADER ----------------
st.markdown('<div class="exec-title">Institutional AML/KYC Recertification</div>', unsafe_allow_html=True)
st.markdown(
    '<div class="exec-subtitle">Correspondent Banking Compliance Suite — Automated Extraction, FATF/UBO Guardrails, External Screening & Audit Sign-off</div>',
    unsafe_allow_html=True,
)

# จองตำแหน่ง status และ empty state คงที่ เพื่อไม่ให้ตำแหน่ง st.tabs เลื่อนและล้างหน้าจอต้อนรับทันทีตอนกดรัน
status_placeholder = st.empty()
empty_state_placeholder = st.empty()

# ---------------- RUN GRAPH ----------------
if run_btn:
    pdf_path = None
    if uploaded_file is not None:
        with tempfile.NamedTemporaryFile(delete=False, suffix=".pdf") as tmp:
            tmp.write(uploaded_file.read())
            pdf_path = tmp.name
    elif selected_sample != "-- เลือกเอกสาร --":
        pdf_path = os.path.join(sample_dir, selected_sample)
    else:
        st.warning("กรุณาอัปโหลดไฟล์ PDF หรือเลือกไฟล์ตัวอย่างด้านซ้ายก่อนครับ")

    if pdf_path:
        empty_state_placeholder.empty()
        st.session_state.thread_id = f"kyc-{uuid.uuid4().hex[:8]}"
        st.session_state.final_report = None
        st.session_state.bod_results = []
        st.session_state.enforcement_result = None
        st.session_state.indirect_ubo_results = []
        st.session_state.extracted_bod_names = []
        st.session_state.extracted_bod_pages = []
        config = {"configurable": {"thread_id": st.session_state.thread_id}}

        with status_placeholder.status("กำลังประมวลผลเอกสารด้วย LangGraph...", expanded=True) as status:
            st.write("1. คัดกรองหน้าเอกสาร AML/UBO ด้วย PyMuPDF")
            st.write("2. สกัดข้อมูล AML Checklist และอ่านตารางผู้ถือหุ้นด้วย Vision LLM แบบขนาน")
            st.write("3. ตรวจสอบ Grounding, กฎ UBO >= 25% และ FATF Jurisdiction ด้วยโค้ด Python")
            st.session_state.kyc_graph.invoke({"pdf_path": pdf_path}, config=config)
            st.write("4. สกัดรายชื่อคณะกรรมการ (Board of Directors) อัตโนมัติจากเอกสาร")
            bod_ext = extract_bod_names_from_pdf(pdf_path)
            st.session_state.extracted_bod_names = bod_ext.get("names", [])
            st.session_state.extracted_bod_pages = bod_ext.get("pages", [])
            status.update(label="ประมวลผลเสร็จสิ้น — หยุดพักที่จุด Human-in-the-Loop รอการตรวจสอบ", state="complete")

# ---------------- EMPTY STATE ----------------
if not st.session_state.thread_id:
    empty_state_placeholder.markdown(
        """
        <div class="info-card" style="text-align:center; padding:3rem 1.5rem; margin-top:1rem;">
            <div style="font-size:1.1rem; font-weight:600; color:#1E293B; margin-bottom:0.4rem;">พร้อมเริ่มการทบทวนข้อมูล AML/KYC ประจำปี</div>
            <div style="font-size:0.9rem; color:#64748B;">เลือกไฟล์ 56-1 One Report หรือ Annual Report จากแถบด้านซ้าย แล้วกด <b>เริ่มตรวจสอบ AML/KYC</b></div>
        </div>
        """,
        unsafe_allow_html=True,
    )
else:
    empty_state_placeholder.empty()

# ---------------- MAIN DASHBOARD ----------------
if st.session_state.thread_id:
    config = {"configurable": {"thread_id": st.session_state.thread_id}}
    snapshot = st.session_state.kyc_graph.get_state(config)
    vals = snapshot.values

    if vals:
        tid = st.session_state.thread_id
        legal_obj = vals.get("verified_aml", {}).get("legal_name", {})
        bank_name_default = legal_obj.get("quote") or legal_obj.get("answer") or "Target Bank"
        if bank_name_default.lower() in ["found", "not found", "none", ""]:
            bank_name_default = os.path.basename(vals.get("pdf_path", "Target Bank")).replace(".pdf", "")

        jur = vals.get("jurisdiction_risk", {})
        ubo_over_25 = vals.get("ubo_over_25", [])
        listed_info = check_listed_exemption(bank_name_default, vals.get("aml_text", ""))

        overall_risk = compute_overall_risk(
            jurisdiction_risk=jur,
            ubo_over_25=ubo_over_25,
            bod_results=st.session_state.bod_results,
            enforcement_result=st.session_state.enforcement_result,
        )

        # เตรียม DataFrame AML ไว้ล่วงหน้าสำหรับแสดงผลและ Export
        aml_rows = []
        for field_name, data in vals.get("verified_aml", {}).items():
            status_str = data.get("verification_status", "")
            icon = "🟢" if status_str == "VERIFIED" else ("🔴" if "HALLUCINATION" in status_str else "🟡")
            aml_rows.append({
                "Field": field_name,
                "Status": f"{icon} {status_str}",
                "Answer": data.get("answer", ""),
                "Page": data.get("page_number", "-"),
                "Verbatim Quote (หลักฐานอ้างอิง)": data.get("quote", ""),
            })
        df_aml = pd.DataFrame(aml_rows)

        # ---------------- OVERALL RISK BANNER ----------------
        css_map = {"LOW": "risk-low", "MEDIUM": "risk-medium", "HIGH": "risk-high", "WATCHLIST": "risk-watchlist"}
        reasons_str = " • ".join(overall_risk["reasons"])
        st.markdown(
            f"""
            <div class="risk-banner {css_map.get(overall_risk['level'], 'risk-low')}">
                <div>
                    <div style="font-size:0.75rem;font-weight:700;text-transform:uppercase;letter-spacing:0.05em;opacity:0.8;">Counterparty Risk Rating — {bank_name_default}</div>
                    <div style="font-size:1.1rem;font-weight:700;margin-top:0.15rem;">{overall_risk['badge']}</div>
                    <div style="font-size:0.86rem;margin-top:0.2rem;">{reasons_str}</div>
                </div>
            </div>
            """,
            unsafe_allow_html=True,
        )

        # ---------------- KPI METRICS ROW ----------------
        k1, k2, k3, k4 = st.columns(4)
        with k1:
            st.markdown(f'<div class="kpi-card"><div class="kpi-label">Total Pages</div><div class="kpi-value">{vals.get("total_pages", 0)} หน้า</div></div>', unsafe_allow_html=True)
        with k2:
            st.markdown(f'<div class="kpi-card"><div class="kpi-label">Filtered AML Pages</div><div class="kpi-value">{len(vals.get("aml_page_numbers", []))} หน้า</div></div>', unsafe_allow_html=True)
        with k3:
            st.markdown(f'<div class="kpi-card"><div class="kpi-label">Tokens Consumed</div><div class="kpi-value">{vals.get("total_tokens", 0):,}</div></div>', unsafe_allow_html=True)
        with k4:
            st.markdown(f'<div class="kpi-card"><div class="kpi-label">Needs Review</div><div class="kpi-value">{len(vals.get("needs_review_fields", []))} ฟิลด์</div></div>', unsafe_allow_html=True)

        st.markdown("<div style='height:1.25rem'></div>", unsafe_allow_html=True)

        # ---------------- TABBED WORKSPACE ----------------
        tab1, tab2, tab3, tab4 = st.tabs([
            "1. Overview & KYC Checklist",
            "2. UBO & Shareholding",
            "3. External Screening (BoD & Watchlist)",
            "4. Audit Sign-off & Export",
        ])

        # ==================== TAB 1: OVERVIEW & KYC ====================
        with tab1:
            c1, c2 = st.columns(2)
            with c1:
                fatf_st = jur.get("fatf_status", "UNKNOWN")
                color_f = "#059669" if fatf_st == "STANDARD" else ("#DC2626" if "BLACK" in fatf_st else "#D97706")
                st.markdown(
                    f"""
                    <div class="info-card">
                        <div class="info-card-title">FATF Jurisdiction Risk</div>
                        <div class="info-card-status" style="color:{color_f};">{fatf_st}</div>
                        <div class="info-card-desc">{jur.get('action', '-')}</div>
                    </div>
                    """,
                    unsafe_allow_html=True,
                )
            with c2:
                color_l = "#059669" if listed_info["is_listed_exempt"] else "#D97706"
                st.markdown(
                    f"""
                    <div class="info-card">
                        <div class="info-card-title">Listed Entity UBO Exemption</div>
                        <div class="info-card-status" style="color:{color_l};">{listed_info['status']}</div>
                        <div class="info-card-desc">{listed_info['note']}</div>
                    </div>
                    """,
                    unsafe_allow_html=True,
                )

            st.markdown("<div style='height:1rem'></div>", unsafe_allow_html=True)
            st.markdown('<div class="sec-header">AML/KYC Extraction Checklist (Citation Grounded)</div>', unsafe_allow_html=True)
            st.dataframe(df_aml, use_container_width=True, hide_index=True)

        # ==================== TAB 2: UBO & VISION ====================
        with tab2:
            col_ubo, col_img = st.columns([1.15, 1])
            with col_ubo:
                st.markdown('<div class="sec-header">Shareholding Structure & UBO Threshold (>= 25%)</div>', unsafe_allow_html=True)
                sh_list = vals.get("ubo_findings", {}).get("shareholders", [])
                if sh_list:
                    st.dataframe(pd.DataFrame(sh_list), use_container_width=True, hide_index=True)
                else:
                    st.info("ไม่พบรายชื่อผู้ถือหุ้นที่ชัดเจนในหน้าที่คัดกรอง (ตีเป็น Needs Review)")

                st.markdown("<div style='height:0.75rem'></div>", unsafe_allow_html=True)
                with st.expander("Multi-Tier Indirect UBO Calculator (คำนวณผู้ถือหุ้นทางอ้อมหลายชั้น)"):
                    st.caption("รูปแบบ: `ชื่อผู้ถือหุ้น: สัดส่วนชั้น1, สัดส่วนชั้น2` เช่น `Mr. Somchai: 60, 50`")
                    chain_text = st.text_area(
                        "โครงสร้างถือหุ้นทางอ้อม (บรรทัดละ 1 ราย):",
                        value="Mr. Somchai (via Holding A): 60, 50\nMs. Suda (via Holding B): 40, 50, 80",
                        height=80,
                    )
                    if st.button("คำนวณ Indirect UBO"):
                        chains = []
                        for line in chain_text.splitlines():
                            if ":" in line:
                                n_part, t_part = line.split(":", 1)
                                tiers = [float(x.strip()) for x in t_part.split(",") if x.strip()]
                                chains.append({"name": n_part.strip(), "tiers": tiers})
                        st.session_state.indirect_ubo_results = calculate_indirect_ubo(chains)

                    if st.session_state.indirect_ubo_results:
                        st.dataframe(pd.DataFrame(st.session_state.indirect_ubo_results), use_container_width=True, hide_index=True)

            with col_img:
                st.markdown('<div class="sec-header">Source Document Pages (Vision LLM Input)</div>', unsafe_allow_html=True)
                imgs = vals.get("ubo_images_b64", [])
                if imgs:
                    for idx, b64_str in enumerate(imgs):
                        st.image(
                            base64.b64decode(b64_str),
                            caption=f"Page {vals.get('ubo_page_numbers', [idx+1])[idx]}",
                            use_container_width=True,
                        )
                else:
                    st.info("ไม่มีภาพ Org Chart")

        # ==================== TAB 3: EXTERNAL SCREENING ====================
        with tab3:
            st.markdown('<div class="sec-header">Regulatory Enforcement & Watchlist (3-Year Lookback)</div>', unsafe_allow_html=True)
            c_e1, c_e2 = st.columns([2.5, 1])
            with c_e1:
                enf_bank_input = st.text_input("ชื่อธนาคารสำหรับค้นประวัติการถูกปรับ:", value=bank_name_default, key=f"enf_{tid}")
            with c_e2:
                st.markdown("<div style='height:1.7rem'></div>", unsafe_allow_html=True)
                if st.button("ตรวจประวัติ Enforcement", use_container_width=True):
                    with st.spinner(f"กำลังค้นประวัติการถูกปรับย้อนหลัง 3 ปีของ {enf_bank_input}..."):
                        st.session_state.enforcement_result = screen_regulatory_enforcement(enf_bank_input)
                    st.rerun()

            if st.session_state.enforcement_result:
                enf = st.session_state.enforcement_result
                if enf.get("watchlist_status") in ["WATCHLIST", "HIGH_RISK"]:
                    st.error(f"**สถานะ: {enf.get('watchlist_status')}** — {enf.get('fines_summary')}")
                else:
                    st.success(f"**สถานะ: {enf.get('watchlist_status')}** — {enf.get('fines_summary')}")

                res_risks = enf.get("residual_risks", {})
                if res_risks:
                    r1, r2, r3, r4 = st.columns(4)
                    risk_cards = [
                        (r1, "Internal Control Gaps", res_risks.get("internal_control_gaps", "-")),
                        (r2, "Heightened Scrutiny", res_risks.get("heightened_scrutiny", "-")),
                        (r3, "Ongoing Litigation", res_risks.get("ongoing_litigation", "-")),
                        (r4, "Reputational Impact", res_risks.get("reputational_impact", "-")),
                    ]
                    for col, label, val in risk_cards:
                        with col:
                            st.markdown(
                                f'<div class="risk-detail-card">'
                                f'<div class="risk-detail-title">{label}</div>'
                                f'<div class="risk-detail-body">{val}</div>'
                                f'</div>',
                                unsafe_allow_html=True,
                            )
                if enf.get("sources"):
                    st.caption("Sources: " + " | ".join(enf["sources"]))

            st.markdown("<div style='height:1.25rem'></div>", unsafe_allow_html=True)
            st.markdown('<div class="sec-header">Board of Directors & Executive Screening (PEP / Sanctions / Adverse Media)</div>', unsafe_allow_html=True)
            c_b1, c_b2 = st.columns([1, 2])
            with c_b1:
                org_input = st.text_input("ชื่อธนาคาร/องค์กร:", value=bank_name_default, key=f"bod_{tid}")
            with c_b2:
                default_bod_text = "\n".join(st.session_state.extracted_bod_names) if st.session_state.extracted_bod_names else ""
                if st.session_state.extracted_bod_names:
                    st.caption(
                        f"ดึงรายชื่อกรรมการอัตโนมัติได้ {len(st.session_state.extracted_bod_names)} รายชื่อ "
                        f"จากหน้า {st.session_state.extracted_bod_pages} — RM สามารถลบหรือแก้ไขเหลือเฉพาะรายชื่อที่ต้องการคัดกรองได้"
                    )
                names_input = st.text_area(
                    "รายชื่อกรรมการ/ผู้บริหาร (บรรทัดละ 1 ชื่อ):",
                    value=default_bod_text,
                    height=180,
                    key=f"bod_names_{tid}",
                )

            if st.button("รันคัดกรองกรรมการ (Parallel Web Search)"):
                name_list = [n.strip() for n in names_input.splitlines() if n.strip()]
                if name_list:
                    with st.spinner(f"กำลังค้นหาข้อมูล PEP / Sanctions / ข่าวลบ สำหรับ {len(name_list)} รายชื่อ..."):
                        st.session_state.bod_results = screen_bod_list(name_list, organization=org_input)
                    st.rerun()
                else:
                    st.warning("กรุณากรอกรายชื่ออย่างน้อย 1 ชื่อ")

            if st.session_state.bod_results:
                st.dataframe(pd.DataFrame(st.session_state.bod_results), use_container_width=True, hide_index=True)

        # ==================== TAB 4: AUDIT SIGN-OFF & EXPORT ====================
        with tab4:
            st.markdown('<div class="sec-header">Human-in-the-Loop Sign-off & Audit Trail</div>', unsafe_allow_html=True)
            c_rm1, c_rm2 = st.columns([1, 2])
            with c_rm1:
                rm_name = st.text_input("Reviewer Name (ชื่อ RM ผู้ตรวจสอบ):", value="Arthit Buranasing (FI RM)")
            with c_rm2:
                rm_remarks = st.text_input(
                    "RM Remarks (หมายเหตุประกอบการอนุมัติ):",
                    value="Verified AML/KYC checklist, UBO exemption, and external screening results.",
                )

            if snapshot.next:
                st.info(f"**Human-in-the-Loop Checkpoint:** ระบบหยุดพักก่อนเข้า Node `{snapshot.next[0]}` กรุณาตรวจสอบข้อมูลให้ครบถ้วนแล้วกดอนุมัติ")
                if st.button("Approve & Generate Final Report", type="primary"):
                    with st.spinner("กำลังออกรายงานและบันทึก Audit Trail..."):
                        final_state = st.session_state.kyc_graph.invoke(None, config=config)
                        rep = final_state["final_report"]
                        rep["overall_risk"] = overall_risk
                        rep["listed_exemption"] = listed_info
                        rep["indirect_ubo"] = st.session_state.indirect_ubo_results
                        rep["bod_screening"] = st.session_state.bod_results
                        rep["regulatory_enforcement"] = st.session_state.enforcement_result
                        rep["audit_trail"] = {
                            "approved_by": rm_name,
                            "rm_remarks": rm_remarks,
                            "approved_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                        }
                        rep["executive_memo"] = generate_executive_memo(
                            bank_name=bank_name_default,
                            overall_risk=overall_risk,
                            jurisdiction_risk=jur,
                            listed_exemption=listed_info,
                            bod_results=st.session_state.bod_results,
                            enforcement_result=st.session_state.enforcement_result,
                            rm_name=rm_name,
                            rm_remarks=rm_remarks,
                        )
                        st.session_state.final_report = rep
                    st.rerun()

            if st.session_state.final_report:
                rep = st.session_state.final_report
                met = rep["metrics"]
                st.success(
                    f"อนุมัติและบันทึก Audit Trail เรียบร้อย  |  "
                    f"Latency: {met['total_latency_sec']}s  |  "
                    f"Cost: ${met['total_cost_usd']}  |  "
                    f"Tokens: {met['total_tokens']:,}"
                )

                st.markdown('<div class="sec-header">Executive Summary Memo</div>', unsafe_allow_html=True)
                st.text_area("พร้อมก๊อปปี้ส่งอนุมัติหัวหน้าแผนก:", value=rep.get("executive_memo", ""), height=130)

                c_dl1, c_dl2 = st.columns(2)
                with c_dl1:
                    st.download_button(
                        label="ดาวน์โหลดรายงานฉบับเต็ม (JSON)",
                        data=json.dumps(rep, indent=2, ensure_ascii=False),
                        file_name="kyc_recertification_report.json",
                        mime="application/json",
                        use_container_width=True,
                    )
                with c_dl2:
                    excel_buf = io.BytesIO()
                    with pd.ExcelWriter(excel_buf, engine="openpyxl") as writer:
                        pd.DataFrame([{
                            "Bank": bank_name_default,
                            "Overall_Risk": rep["overall_risk"]["badge"],
                            "FATF_Status": jur.get("fatf_status", "-"),
                            "Listed_Exemption": listed_info.get("status", "-"),
                            "Approved_By": rep["audit_trail"]["approved_by"],
                            "Approved_At": rep["audit_trail"]["approved_at"],
                            "RM_Remarks": rep["audit_trail"]["rm_remarks"],
                        }]).to_excel(writer, sheet_name="Audit_Summary", index=False)
                        df_aml.to_excel(writer, sheet_name="AML_KYC_Checklist", index=False)
                        pd.DataFrame(rep.get("ubo_shareholders", [])).to_excel(writer, sheet_name="UBO_Shareholders", index=False)
                        if rep.get("bod_screening"):
                            pd.DataFrame(rep["bod_screening"]).to_excel(writer, sheet_name="BoD_Screening", index=False)
                        if rep.get("regulatory_enforcement"):
                            pd.DataFrame([rep["regulatory_enforcement"]]).to_excel(writer, sheet_name="Enforcement_Watchlist", index=False)
                    st.download_button(
                        label="ดาวน์โหลดรายงานฉบับเต็ม (Excel .xlsx — 5 ชีต)",
                        data=excel_buf.getvalue(),
                        file_name="kyc_recertification_report.xlsx",
                        mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                        use_container_width=True,
                    )