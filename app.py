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
from src.bod_screener import screen_bod_list
from src.enforcement import screen_regulatory_enforcement
from src.ubo_analyzer import check_listed_exemption, calculate_indirect_ubo
from src.risk_engine import compute_overall_risk, generate_executive_memo

st.set_page_config(
    page_title="Institutional AML/KYC Recertification Agent",
    page_icon="🏦",
    layout="wide",
)

# ---------------- SESSION STATE ----------------
defaults = {
    "kyc_graph": build_kyc_graph(),
    "thread_id": None,
    "final_report": None,
    "bod_results": [],
    "enforcement_result": None,
    "indirect_ubo_results": [],
}
for k, v in defaults.items():
    if k not in st.session_state:
        st.session_state[k] = v

# ---------------- HEADER ----------------
st.title("🏦 Institutional AML/KYC Recertification Agent")
st.caption(
    "Enterprise FI Compliance Suite: LangGraph Parallel Extraction + FATF/UBO Guardrails "
    "+ BoD & Regulatory Watchlist Screening + Risk Rating Engine + HITL Audit Trail"
)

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
        st.session_state.enforcement_result = None
        st.session_state.indirect_ubo_results = []
        config = {"configurable": {"thread_id": st.session_state.thread_id}}

        with st.status("กำลังประมวลผลด้วย LangGraph (Parallel Execution)...", expanded=True) as status:
            st.write("1️⃣ คัดกรองหน้าเอกสาร AML/UBO ด้วย PyMuPDF...")
            st.write("2️⃣ รัน AML Reader Node และ UBO Vision Node ขนานกัน...")
            st.write("3️⃣ ตรวจสอบ Grounding, กฎ UBO >= 25% และ FATF Jurisdiction ด้วยโค้ด Python...")
            st.session_state.kyc_graph.invoke({"pdf_path": pdf_path}, config=config)
            status.update(label="🛑 หยุดพักที่จุด Human-in-the-Loop (รอ RM ตรวจสอบและอนุมัติ)", state="complete")

# ---------------- MAIN DASHBOARD ----------------
if st.session_state.thread_id:
    config = {"configurable": {"thread_id": st.session_state.thread_id}}
    snapshot = st.session_state.kyc_graph.get_state(config)
    vals = snapshot.values

    if vals:
        bank_name_default = (
            vals.get("verified_aml", {}).get("legal_name", {}).get("quote")
            or vals.get("verified_aml", {}).get("legal_name", {}).get("answer")
            or "Target Bank"
        )
        jur = vals.get("jurisdiction_risk", {})
        ubo_over_25 = vals.get("ubo_over_25", [])
        listed_info = check_listed_exemption(bank_name_default, vals.get("aml_text", ""))

        # คำนวณ Overall Risk Rating แบบ Real-time จากทุกโมดูล
        overall_risk = compute_overall_risk(
            jurisdiction_risk=jur,
            ubo_over_25=ubo_over_25,
            bod_results=st.session_state.bod_results,
            enforcement_result=st.session_state.enforcement_result,
        )

        # ---------------- OVERALL RISK BANNER ----------------
        st.divider()
        risk_lv = overall_risk["level"]
        risk_msg = f"**Overall Risk Rating: {overall_risk['badge']}** — เหตุผล: " + " | ".join(overall_risk["reasons"])
        if risk_lv == "WATCHLIST":
            st.error(risk_msg)
        elif risk_lv == "HIGH":
            st.warning(risk_msg)
        elif risk_lv == "MEDIUM":
            st.info(risk_msg)
        else:
            st.success(risk_msg)

        # ---------------- METRICS BAR ----------------
        m1, m2, m3, m4 = st.columns(4)
        m1.metric("จำนวนหน้าทั้งหมด", f"{vals.get('total_pages', 0)} หน้า")
        m2.metric("คัดกรองเหลือ (AML)", f"{len(vals.get('aml_page_numbers', []))} หน้า")
        m3.metric("Tokens สะสม", f"{vals.get('total_tokens', 0):,}")
        m4.metric("ฟิลด์ที่ต้องตรวจ (Needs Review)", f"{len(vals.get('needs_review_fields', []))} ฟิลด์")

        # ---------------- MODULE 4: FATF & LISTED EXEMPTION ----------------
        c_fatf, c_list = st.columns(2)
        with c_fatf:
            st.subheader("🌍 ความเสี่ยงประเทศ (FATF Check)")
            fatf_status = jur.get("fatf_status", "UNKNOWN")
            if fatf_status == "FATF_BLACK_LIST":
                st.error(f"🔴 **{fatf_status}** ({jur.get('country_input')}) — {jur.get('action')}")
            elif fatf_status == "FATF_GREY_LIST":
                st.warning(f"🟠 **{fatf_status}** ({jur.get('country_input')}) — {jur.get('action')}")
            elif fatf_status == "STANDARD":
                st.success(f"🟢 **{fatf_status}** ({jur.get('country_input')}) — {jur.get('action')}")
            else:
                st.info(f"🟡 **{fatf_status}** — {jur.get('action')}")

        with c_list:
            st.subheader("🏛️ เกณฑ์ข้อยกเว้นบริษัทจดทะเบียน (UBO)")
            if listed_info["is_listed_exempt"]:
                st.success(f"🟢 **{listed_info['status']}** — {listed_info['note']}")
            else:
                st.warning(f"🟡 **{listed_info['status']}** — {listed_info['note']}")

        # ---------------- PHASE 1: AML/KYC CHECKLIST ----------------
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

        # ---------------- UBO VISION & MULTI-TIER CALCULATOR ----------------
        col_ubo, col_img = st.columns([1.2, 1])
        with col_ubo:
            st.subheader("👥 โครงสร้างผู้ถือหุ้น & เกณฑ์ UBO (>= 25%)")
            sh_list = vals.get("ubo_findings", {}).get("shareholders", [])
            if sh_list:
                st.dataframe(pd.DataFrame(sh_list), use_container_width=True, hide_index=True)
            else:
                st.info("ไม่พบรายชื่อผู้ถือหุ้นที่ชัดเจนในหน้าที่คัดกรอง (ตีเป็น Needs Review)")

            with st.expander("🧮 โมดูล 3: คำนวณผู้ถือหุ้นทางอ้อมหลายชั้น (Multi-Tier Indirect UBO)"):
                st.caption("กรอกรูปแบบ: `ชื่อผู้ถือหุ้น: สัดส่วนชั้น1, สัดส่วนชั้น2` (เช่น `Mr. Somchai: 60, 50`)")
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

        # ---------------- MODULE 2: REGULATORY ENFORCEMENT & WATCHLIST ----------------
        st.divider()
        st.subheader("⚖️ โมดูล 2: ตรวจสอบประวัติค่าปรับและ Watchlist (Regulatory Enforcement - 3 ปีย้อนหลัง)")
        c_enf1, c_enf2 = st.columns([2, 1])
        with c_enf1:
            enf_bank_input = st.text_input("ชื่อธนาคารสำหรับค้นประวัติการถูกปรับ:", value=bank_name_default, key="enf_bank")
        with c_enf2:
            st.write("")
            st.write("")
            if st.button("🔎 ตรวจประวัติ Regulatory Enforcement", use_container_width=True):
                with st.spinner(f"กำลังค้นประวัติการถูกปรับย้อนหลัง 3 ปีของ {enf_bank_input}..."):
                    st.session_state.enforcement_result = screen_regulatory_enforcement(enf_bank_input)
                st.rerun()

        if st.session_state.enforcement_result:
            enf = st.session_state.enforcement_result
            if enf.get("watchlist_status") in ["WATCHLIST", "HIGH_RISK"]:
                st.error(f"🔴 **สถานะ: {enf.get('watchlist_status')}** — {enf.get('fines_summary')}")
            else:
                st.success(f"🟢 **สถานะ: {enf.get('watchlist_status')}** — {enf.get('fines_summary')}")

            res_risks = enf.get("residual_risks", {})
            if res_risks:
                r1, r2, r3, r4 = st.columns(4)
                r1.metric("Internal Control Gaps", str(res_risks.get("internal_control_gaps", "-")))
                r2.metric("Heightened Scrutiny", str(res_risks.get("heightened_scrutiny", "-")))
                r3.metric("Ongoing Litigation", str(res_risks.get("ongoing_litigation", "-")))
                r4.metric("Reputational Impact", str(res_risks.get("reputational_impact", "-")))
            if enf.get("sources"):
                st.caption("แหล่งอ้างอิง: " + " | ".join(enf["sources"]))

        # ---------------- MODULE 1: BoD INDIVIDUAL SCREENING ----------------
        st.divider()
        st.subheader("🔍 โมดูล 1: คัดกรองกรรมการและผู้บริหารรายบุคคล (PEP / Sanctions / Adverse Media)")
        c_org, c_names = st.columns([1, 2])
        with c_org:
            org_input = st.text_input("ชื่อธนาคาร/องค์กร:", value=bank_name_default, key="bod_org")
        with c_names:
            names_input = st.text_area(
                "รายชื่อกรรมการ/ผู้บริหาร (บรรทัดละ 1 ชื่อ):",
                value="Chartsiri Sophonpanich\nSingh Tangtatswas",
                height=90,
            )

        if st.button("🔎 รันคัดกรองกรรมการ (Web Search Screening)"):
            name_list = [n.strip() for n in names_input.splitlines() if n.strip()]
            if name_list:
                with st.spinner(f"กำลังค้นหาข้อมูล PEP / Sanctions / ข่าวลบ สำหรับ {len(name_list)} รายชื่อ..."):
                    st.session_state.bod_results = screen_bod_list(name_list, organization=org_input)
                st.rerun()
            else:
                st.warning("กรุณากรอกรายชื่ออย่างน้อย 1 ชื่อ")

        if st.session_state.bod_results:
            st.dataframe(pd.DataFrame(st.session_state.bod_results), use_container_width=True, hide_index=True)

        # ---------------- AUDIT TRAIL & HUMAN-IN-THE-LOOP APPROVAL ----------------
        st.divider()
        st.subheader("✍️ Audit Trail & Human-in-the-Loop Sign-off")
        c_rm1, c_rm2 = st.columns([1, 2])
        with c_rm1:
            rm_name = st.text_input("ชื่อ RM ผู้ตรวจสอบ (Reviewer Name):", value="Arthit Buranasing (FI RM)")
        with c_rm2:
            rm_remarks = st.text_input(
                "หมายเหตุประกอบการอนุมัติ (RM Remarks):",
                value="Verified AML/KYC checklist, UBO exemption, and external screening results.",
            )

        if snapshot.next:
            st.warning(f"🛑 **Human-in-the-Loop:** ระบบหยุดพักก่อนเข้า Node `{snapshot.next[0]}` กรุณาตรวจสอบผลทั้งหมดและลงชื่อ RM ก่อนกดอนุมัติ")
            if st.button("✅ Approve & Generate Final Report (อนุมัติโดย RM)", type="primary"):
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
                f"✅ **อนุมัติและบันทึก Audit Trail เรียบร้อย!** | "
                f"⏱️ Latency: **{met['total_latency_sec']}s** | "
                f"💰 Cost: **${met['total_cost_usd']}** | "
                f"📊 Total Tokens: **{met['total_tokens']:,}**"
            )

            st.subheader("📝 Executive Summary Memo (พร้อมส่งอนุมัติหัวหน้าแผนก)")
            st.text_area("ก๊อปปี้ข้อความด้านล่างไปใช้งานได้ทันที:", value=rep.get("executive_memo", ""), height=130)

            c_dl1, c_dl2 = st.columns(2)
            with c_dl1:
                st.download_button(
                    label="⬇️ ดาวน์โหลดรายงานฉบับเต็ม (JSON)",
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
                    label="⬇️ ดาวน์โหลดรายงานฉบับเต็ม (Excel .xlsx - 5 ชีต)",
                    data=excel_buf.getvalue(),
                    file_name="kyc_recertification_report.xlsx",
                    mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    use_container_width=True,
                )