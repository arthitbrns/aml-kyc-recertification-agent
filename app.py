import base64
import io
import json
import os
import tempfile
import uuid
import pandas as pd
import streamlit as st

from src.graph import build_kyc_graph
from src.bod_screener import screen_bod_list

st.set_page_config(
    page_title="Institutional AML/KYC Recertification Agent",
    page_icon="🏦",
    layout="wide",
)

if "kyc_graph" not in st.session_state:
    st.session_state.kyc_graph = build_kyc_graph()
if "thread_id" not in st.session_state:
    st.session_state.thread_id = None
if "final_report" not in st.session_state:
    st.session_state.final_report = None
if "bod_results" not in st.session_state:
    st.session_state.bod_results = []

# ---------------- HEADER ----------------
st.title("🏦 Institutional AML/KYC Recertification Agent")
st.caption("Phase 1 + Phase 2A: LangGraph Parallel Extraction + Python FATF/UBO Guardrails + BoD PEP/Sanctions Screening + HITL")

# ---------------- SIDEBAR ----------------
with st.sidebar:
    st.header("📄 เลือกเอกสาร Annual Report")
    uploaded_file = st.file_uploader("อัปโหลดไฟล์ PDF", type=["pdf"])

    sample_dir = os.path.join("data", "sample_pdfs")
    sample_files = [f for f in os.listdir(sample_dir) if f.endswith(".pdf")] if os.path.exists(sample_dir) else []
    selected_sample = st.selectbox("หรือเลือกไฟล์ตัวอย่างในเครื่อง:", ["-- ไม่เลือก --"] + sample_files)

    run_btn = st.button("🚀 เริ่มตรวจสอบ AML/KYC", type="primary", use_container_width=True)

# ---------------- RUN GRAPH (STEP 1: PAUSE AT HITL) ----------------
if run_btn:
    pdf_path = None
    if uploaded_file is not None:
        with tempfile.NamedTemporaryFile(delete=False, suffix=".pdf") as tmp:
            tmp.write(uploaded_file.read())
            pdf_path = tmp.name
    elif selected_sample != "-- ไม่เลือก --":
        pdf_path = os.path.join(sample_dir, selected_sample)
    else:
        st.warning("กรุณาอัปโหลดไฟล์ PDF หรือเลือกไฟล์ตัวอย่างด้านซ้ายก่อนครับ")

    if pdf_path:
        st.session_state.thread_id = f"kyc-{uuid.uuid4().hex[:8]}"
        st.session_state.final_report = None
        st.session_state.bod_results = []
        config = {"configurable": {"thread_id": st.session_state.thread_id}}

        with st.status("กำลังประมวลผลด้วย LangGraph (Parallel Execution)...", expanded=True) as status:
            st.write("1️⃣ คัดกรองหน้าเอกสาร AML/UBO ด้วย PyMuPDF...")
            st.write("2️⃣ รัน AML Reader Node และ UBO Vision Node ขนานกัน...")
            st.write("3️⃣ ตรวจสอบ Grounding, กฎ UBO >= 25% และ FATF Jurisdiction ด้วยโค้ด Python...")
            st.session_state.kyc_graph.invoke({"pdf_path": pdf_path}, config=config)
            status.update(label="🛑 หยุดพักที่จุด Human-in-the-Loop (รอ RM ตรวจสอบและอนุมัติ)", state="complete")

# ---------------- DISPLAY STATE & HUMAN-IN-THE-LOOP ----------------
if st.session_state.thread_id:
    config = {"configurable": {"thread_id": st.session_state.thread_id}}
    snapshot = st.session_state.kyc_graph.get_state(config)
    vals = snapshot.values

    if vals:
        st.divider()
        m1, m2, m3, m4 = st.columns(4)
        m1.metric("จำนวนหน้าทั้งหมด", f"{vals.get('total_pages', 0)} หน้า")
        m2.metric("คัดกรองเหลือ (AML)", f"{len(vals.get('aml_page_numbers', []))} หน้า")
        m3.metric("Tokens สะสม", f"{vals.get('total_tokens', 0):,}")
        m4.metric("ฟิลด์ที่ต้องตรวจ (Needs Review)", f"{len(vals.get('needs_review_fields', []))} ฟิลด์")

        # แสดงผล FATF Jurisdiction Risk (Phase 2A)
        jur = vals.get("jurisdiction_risk", {})
        if jur:
            st.subheader("🌍 การตรวจสอบความเสี่ยงประเทศ (FATF Jurisdiction Check)")
            fatf_status = jur.get("fatf_status", "UNKNOWN")
            if fatf_status == "FATF_BLACK_LIST":
                st.error(f"🔴 **{fatf_status}** ({jur.get('country_input')}) — {jur.get('action')}")
            elif fatf_status == "FATF_GREY_LIST":
                st.warning(f"🟠 **{fatf_status}** ({jur.get('country_input')}) — {jur.get('action')}")
            elif fatf_status == "STANDARD":
                st.success(f"🟢 **{fatf_status}** ({jur.get('country_input')}) — {jur.get('action')}")
            else:
                st.info(f"🟡 **{fatf_status}** — {jur.get('action')}")

        # ตารางผลลัพธ์ AML/KYC
        st.subheader("📋 ผลการสกัดข้อมูล AML/KYC Checklist")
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
        st.dataframe(df_aml, use_container_width=True, hide_index=True)

        # ส่วน UBO & รูปภาพ Org Chart
        col_ubo, col_img = st.columns([1.2, 1])
        with col_ubo:
            st.subheader("👥 โครงสร้างผู้ถือหุ้น & เกณฑ์ UBO (>= 25%)")
            sh_list = vals.get("ubo_findings", {}).get("shareholders", [])
            if sh_list:
                st.dataframe(pd.DataFrame(sh_list), use_container_width=True, hide_index=True)
            else:
                st.info("ไม่พบรายชื่อผู้ถือหุ้นที่ชัดเจนในหน้าที่คัดกรอง (ตีเป็น Needs Review)")

        with col_img:
            st.subheader("🖼️ ภาพหน้าที่ส่งให้ Vision LLM อ่าน")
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

        # ---------------- PHASE 2A: BoD INDIVIDUAL SCREENING ----------------
        st.divider()
        st.subheader("🔍 Phase 2A: คัดกรองกรรมการและผู้บริหารรายบุคคล (PEP / Sanctions / Adverse Media)")
        st.caption("ใช้โมเดล `perplexity/sonar` ค้นเว็บจริงแบบ Parallel (กดรันเฉพาะเมื่อต้องการตรวจสอบเพื่อประหยัดเครดิต)")

        bank_name_default = vals.get("verified_aml", {}).get("legal_name", {}).get("quote") or "Target Bank"
        c_org, c_names = st.columns([1, 2])
        with c_org:
            org_input = st.text_input("ชื่อธนาคาร/องค์กร:", value=bank_name_default)
        with c_names:
            names_input = st.text_area(
                "รายชื่อกรรมการ/ผู้บริหาร (บรรทัดละ 1 ชื่อ):",
                value="Kattiya Indaravijaya\nKobkarn Wattanavrangkul",
                height=90,
            )

        if st.button("🔎 รันคัดกรองกรรมการ (Web Search Screening)"):
            name_list = [n.strip() for n in names_input.splitlines() if n.strip()]
            if name_list:
                with st.spinner(f"กำลังค้นหาข้อมูล PEP / Sanctions / ข่าวลบ สำหรับ {len(name_list)} รายชื่อ..."):
                    st.session_state.bod_results = screen_bod_list(name_list, organization=org_input)
            else:
                st.warning("กรุณากรอกรายชื่ออย่างน้อย 1 ชื่อ")

        if st.session_state.bod_results:
            df_bod = pd.DataFrame(st.session_state.bod_results)
            st.dataframe(df_bod, use_container_width=True, hide_index=True)

        # ---------------- HUMAN-IN-THE-LOOP APPROVAL ----------------
        st.divider()
        if snapshot.next:
            st.warning(f"🛑 **Human-in-the-Loop:** ระบบหยุดพักก่อนเข้า Node `{snapshot.next[0]}` กรุณาตรวจสอบผล AML/UBO/BoD ด้านบนก่อนกดอนุมัติ")
            if st.button("✅ Approve & Generate Final Report (อนุมัติโดย RM)", type="primary"):
                with st.spinner("กำลังออกรายงานและสรุปต้นทุน..."):
                    final_state = st.session_state.kyc_graph.invoke(None, config=config)
                    rep = final_state["final_report"]
                    rep["bod_screening"] = st.session_state.bod_results
                    st.session_state.final_report = rep
                st.rerun()

        if st.session_state.final_report:
            rep = st.session_state.final_report
            met = rep["metrics"]
            st.success(
                f"✅ **อนุมัติและออกรายงานเรียบร้อย!** | "
                f"⏱️ Latency: **{met['total_latency_sec']}s** | "
                f"💰 Cost: **${met['total_cost_usd']}** | "
                f"📊 Total Tokens: **{met['total_tokens']:,}**"
            )

            c_dl1, c_dl2 = st.columns(2)
            with c_dl1:
                st.download_button(
                    label="⬇️ ดาวน์โหลดรายงาน (JSON)",
                    data=json.dumps(rep, indent=2, ensure_ascii=False),
                    file_name="kyc_recertification_report.json",
                    mime="application/json",
                    use_container_width=True,
                )
            with c_dl2:
                excel_buf = io.BytesIO()
                with pd.ExcelWriter(excel_buf, engine="openpyxl") as writer:
                    df_aml.to_excel(writer, sheet_name="AML_KYC_Checklist", index=False)
                    pd.DataFrame(rep.get("ubo_shareholders", [])).to_excel(writer, sheet_name="UBO_Shareholders", index=False)
                    if rep.get("bod_screening"):
                        pd.DataFrame(rep["bod_screening"]).to_excel(writer, sheet_name="BoD_Screening", index=False)
                st.download_button(
                    label="⬇️ ดาวน์โหลดรายงาน (Excel .xlsx)",
                    data=excel_buf.getvalue(),
                    file_name="kyc_recertification_report.xlsx",
                    mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    use_container_width=True,
                )