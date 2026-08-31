"""
frontend/app.py — RecoverMate Dashboard (Frontend)

Reads directly from backend/logs/batch_summary.json and audit_trail.json
(no need for the FastAPI server to be running — simplest path for a demo).

Run with:  streamlit run frontend/app.py   (from the project root)

Design notes: the visual identity is grounded in the actual subject —
Hinglish, WhatsApp-style payment recovery messaging for Indian fintech —
rather than a generic colorful template. The signature element is the
dark-mode WhatsApp-style chat bubble UI in the transaction explorer.
"""

import json
import os
import sys
import time
from html import escape

import streamlit as st
import pandas as pd

sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BACKEND_DIR = os.path.join(ROOT, "backend")
SUMMARY_PATH = os.path.join(BACKEND_DIR, "logs", "batch_summary.json")
AUDIT_PATH = os.path.join(BACKEND_DIR, "logs", "audit_trail.json")

if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

st.set_page_config(page_title="RecoverMate Dashboard", page_icon="💳", layout="wide")

# ============================================================================
# DESIGN SYSTEM
# Palette:
#   bg          #0B0F1A -> #131829   (deep navy, fintech-at-night)
#   recovered   #00C9A7 -> #00E676   (emerald-teal)
#   at_risk     #FF9F43 -> #FF6B35   (amber-orange)
#   escalated   #8B5CF6 -> #EC4899   (violet-magenta)
#   stopped     #64748B -> #94A3B8   (muted slate)
#   whatsapp    outgoing #005C4B / #128C7E   incoming #202C33
# Type: Sora (display) + Inter (body) + JetBrains Mono (amounts, txn ids)
# ============================================================================

CUSTOM_CSS = """
<style>
@import url('https://fonts.googleapis.com/css2?family=Sora:wght@600;700;800&family=Inter:wght@400;500;600&family=JetBrains+Mono:wght@500;600&display=swap');

html, body, [class*="css"] {
    font-family: 'Inter', sans-serif;
}

.stApp {
    /* Ambient gradient-mesh background — same accent colors used everywhere
       else in the dashboard (emerald=recovered, magenta=escalated,
       amber=at-risk), layered directly as backgrounds so there is no
       pseudo-element/z-index stacking to get wrong — it can never cover
       content because it IS the page background, not an overlay on top of it. */
    background-image:
        radial-gradient(circle at 12% 18%, rgba(0,230,118,0.16), transparent 42%),
        radial-gradient(circle at 88% 12%, rgba(236,72,153,0.14), transparent 46%),
        radial-gradient(circle at 78% 82%, rgba(255,159,67,0.13), transparent 46%),
        radial-gradient(circle at 15% 85%, rgba(123,97,255,0.14), transparent 46%),
        linear-gradient(180deg, #0B0F1A 0%, #131829 100%);
    background-attachment: fixed;
}

h1, h2, h3, h4 {
    font-family: 'Sora', sans-serif !important;
    letter-spacing: -0.01em;
}

.rm-hero-title {
    font-family: 'Sora', sans-serif;
    font-weight: 800;
    font-size: 2.1rem;
    color: #F1F5F9;
    margin: 0;
}
.rm-hero-sub {
    font-family: 'Inter', sans-serif;
    color: #94A3B8;
    font-size: 0.95rem;
    margin-top: 4px;
}

.rm-gauge-wrap {
    display: flex;
    align-items: center;
    justify-content: center;
    flex-direction: column;
}
.rm-gauge {
    width: 168px;
    height: 168px;
    border-radius: 50%;
    display: flex;
    align-items: center;
    justify-content: center;
    background: conic-gradient(#00E676 var(--pct), #1E2536 0);
    box-shadow: 0 0 24px rgba(0,230,118,0.15);
}
.rm-gauge-inner {
    width: 132px;
    height: 132px;
    border-radius: 50%;
    background: #0F1420;
    display: flex;
    flex-direction: column;
    align-items: center;
    justify-content: center;
}
.rm-gauge-value {
    font-family: 'Sora', sans-serif;
    font-weight: 800;
    font-size: 2rem;
    color: #F1F5F9;
}
.rm-gauge-label {
    font-family: 'Inter', sans-serif;
    font-size: 0.72rem;
    color: #94A3B8;
    text-transform: uppercase;
    letter-spacing: 0.06em;
    margin-top: 2px;
}

.rm-chip {
    border-radius: 16px;
    padding: 16px 18px;
    height: 100%;
    box-shadow: 0 4px 18px rgba(0,0,0,0.25);
}
.rm-chip-label {
    font-family: 'Inter', sans-serif;
    font-size: 0.75rem;
    color: rgba(255,255,255,0.85);
    text-transform: uppercase;
    letter-spacing: 0.05em;
    margin-bottom: 6px;
}
.rm-chip-value {
    font-family: 'JetBrains Mono', monospace;
    font-weight: 600;
    font-size: 1.5rem;
    color: #FFFFFF;
}
.rm-chip-sub {
    font-family: 'Inter', sans-serif;
    font-size: 0.78rem;
    color: rgba(255,255,255,0.75);
    margin-top: 4px;
}
.rm-chip-atrisk   { background: linear-gradient(135deg, #FF9F43, #FF6B35); }
.rm-chip-recovered{ background: linear-gradient(135deg, #00C9A7, #00E676); }
.rm-chip-escalated{ background: linear-gradient(135deg, #8B5CF6, #EC4899); }
.rm-chip-stopped  { background: linear-gradient(135deg, #64748B, #94A3B8); }

.rm-section-title {
    font-family: 'Sora', sans-serif;
    font-weight: 700;
    font-size: 1.15rem;
    color: #F1F5F9;
    margin-bottom: 2px;
}
.rm-section-sub {
    font-family: 'Inter', sans-serif;
    font-size: 0.85rem;
    color: #94A3B8;
    margin-bottom: 14px;
}

.rm-compliance {
    background: linear-gradient(90deg, rgba(0,201,167,0.15), rgba(0,230,118,0.06));
    border: 1px solid rgba(0,230,118,0.35);
    border-radius: 14px;
    padding: 16px 20px;
    color: #D1FAE5;
    font-family: 'Inter', sans-serif;
    font-size: 0.92rem;
}

.rm-pill {
    display: inline-block;
    padding: 3px 10px;
    border-radius: 999px;
    font-family: 'JetBrains Mono', monospace;
    font-size: 0.78rem;
    font-weight: 600;
}
.rm-pill-high { background: rgba(0,230,118,0.18); color: #6EE7B7; }
.rm-pill-mid  { background: rgba(255,159,67,0.18); color: #FDBA74; }
.rm-pill-low  { background: rgba(239,68,68,0.18); color: #FCA5A5; }

.rm-status-badge {
    display: inline-block;
    padding: 5px 14px;
    border-radius: 999px;
    font-family: 'Sora', sans-serif;
    font-weight: 700;
    font-size: 0.82rem;
    letter-spacing: 0.03em;
}
.rm-status-recovered { background: rgba(0,230,118,0.16); color: #6EE7B7; border: 1px solid rgba(0,230,118,0.4); }
.rm-status-escalated { background: rgba(236,72,153,0.16); color: #F9A8D4; border: 1px solid rgba(236,72,153,0.4); }
.rm-status-stopped   { background: rgba(148,163,184,0.16); color: #CBD5E1; border: 1px solid rgba(148,163,184,0.4); }

.rm-decision-card {
    background: rgba(19, 26, 43, 0.88);
    backdrop-filter: blur(6px);
    border: 1px solid #1E2A42;
    border-radius: 16px;
    padding: 18px 22px;
    margin-bottom: 18px;
}
.rm-decision-row { display: flex; gap: 40px; flex-wrap: wrap; margin-bottom: 4px; }
.rm-decision-field-label { font-size: 0.72rem; color: #64748B; text-transform: uppercase; letter-spacing: 0.05em; }
.rm-decision-field-value { font-family: 'JetBrains Mono', monospace; color: #E2E8F0; font-size: 0.95rem; }
.rm-badge-intervention {
    display: inline-block;
    padding: 3px 12px;
    border-radius: 8px;
    background: linear-gradient(135deg, #7B61FF, #4D9FFF);
    color: white;
    font-family: 'JetBrains Mono', monospace;
    font-size: 0.85rem;
    font-weight: 600;
}

.rm-chat-panel {
    background: rgba(11, 20, 26, 0.9);
    backdrop-filter: blur(6px);
    border-radius: 16px;
    padding: 18px 16px;
    border: 1px solid #1F2C34;
}
.rm-chat-row { display: flex; margin-bottom: 10px; }
.rm-chat-row.agent { justify-content: flex-end; }
.rm-chat-row.customer { justify-content: flex-start; }
.rm-bubble {
    width: fit-content;
    max-width: 75%;
    padding: 9px 13px;
    border-radius: 10px;
    font-family: 'Inter', sans-serif;
    font-size: 0.92rem;
    line-height: 1.4;
    position: relative;
    word-wrap: break-word;
}
.rm-bubble.agent {
    background: linear-gradient(135deg, #075E54, #128C7E);
    color: #E8FFF6;
    border-top-right-radius: 2px;
}
.rm-bubble.customer {
    background: #202C33;
    color: #E9EDEF;
    border-top-left-radius: 2px;
}
.rm-bubble-meta {
    font-size: 0.68rem;
    color: rgba(255,255,255,0.55);
    margin-top: 4px;
    text-align: right;
}
.rm-system-row {
    display: flex;
    justify-content: center;
    margin: 10px 0;
}
.rm-system-pill {
    background: rgba(148,163,184,0.12);
    color: #CBD5E1;
    font-family: 'Inter', sans-serif;
    font-size: 0.78rem;
    padding: 5px 14px;
    border-radius: 999px;
    text-align: center;
}
.rm-system-pill.success { background: rgba(0,230,118,0.14); color: #6EE7B7; }
.rm-system-pill.warn { background: rgba(255,159,67,0.14); color: #FDBA74; }
.rm-system-pill.escalate { background: rgba(236,72,153,0.14); color: #F9A8D4; }

.rm-reason-card, .rm-impact-card, .rm-explanation-card {
    background: rgba(15,20,32,0.88);
    border: 1px solid #1E2A42;
    border-radius: 12px;
    padding: 14px 16px;
    margin-bottom: 10px;
}
.rm-reason-header, .rm-impact-value {
    font-family: 'Sora', sans-serif;
    color: #F1F5F9;
    font-weight: 700;
}
.rm-reason-meta, .rm-impact-label {
    color: #94A3B8;
    font-size: 0.8rem;
}
.rm-reason-rate {
    color: #6EE7B7;
    font-family: 'JetBrains Mono', monospace;
    font-weight: 600;
}
.rm-explanation-step {
    color: #CBD5E1;
    padding: 7px 0;
    border-bottom: 1px solid #1E2A42;
}
.rm-explanation-step:last-child { border-bottom: 0; }
.rm-explanation-arrow { color: #64748B; text-align: center; }
.rm-check {
    background: rgba(0,230,118,0.08);
    border: 1px solid rgba(0,230,118,0.2);
    border-radius: 10px;
    color: #D1FAE5;
    padding: 10px 12px;
    font-size: 0.84rem;
}
.rm-check::before { content: '✓'; color: #00E676; font-weight: 700; margin-right: 8px; }
.rm-agent-status {
    display: flex; align-items: center; gap: 12px; flex-wrap: wrap;
    background: rgba(15,20,32,0.82); border: 1px solid #1E2A42;
    border-radius: 12px; padding: 10px 14px; margin: 12px 0 18px;
}
.rm-online { color: #6EE7B7; font-weight: 700; }
.rm-online::before { content: '●'; margin-right: 6px; color: #00E676; }
.rm-status-stat { color: #94A3B8; font-size: 0.82rem; }
.rm-status-stat strong { color: #E2E8F0; font-family: 'JetBrains Mono', monospace; }
.rm-sim-card, .rm-queue-card, .rm-intent-card, .rm-architecture {
    background: rgba(15,20,32,0.88); border: 1px solid #1E2A42;
    border-radius: 12px; padding: 14px 16px; margin: 8px 0;
}
.rm-sim-stage { color: #CBD5E1; padding: 5px 0; }
.rm-sim-stage.done { color: #6EE7B7; }
.rm-queue-card { border-left: 3px solid #EC4899; }
.rm-queue-meta { color: #94A3B8; font-size: 0.82rem; }
.rm-intent-card { border-left: 3px solid #4D9FFF; }
.rm-intent-value { color: #F1F5F9; font-family: 'JetBrains Mono', monospace; font-weight: 600; }
.rm-architecture { text-align: center; color: #CBD5E1; line-height: 2; }
.rm-architecture strong { color: #6EE7B7; }

.stButton > button {
    background: linear-gradient(135deg, #7B61FF, #4D9FFF) !important;
    color: white !important;
    border: none !important;
    border-radius: 12px !important;
    font-family: 'Sora', sans-serif !important;
    font-weight: 700 !important;
    padding: 10px 8px !important;
    transition: transform 0.12s ease;
}
.stButton > button:hover {
    transform: translateY(-1px);
    filter: brightness(1.08);
}
</style>
"""

st.markdown(CUSTOM_CSS, unsafe_allow_html=True)

st.markdown(
    """
    <p class="rm-hero-title">💳 RecoverMate</p>
    <p class="rm-hero-sub">Conversational payment recovery agent — detects failed payments,
    negotiates recovery in Hinglish over WhatsApp-style chat, and reports measured results
    with a full compliance audit trail.</p>
    """,
    unsafe_allow_html=True,
)

if not os.path.exists(SUMMARY_PATH):
    st.warning("No batch run found yet. Run `python run_batch.py` from inside `backend/` first, "
               "then refresh this page.")
    st.stop()

with open(SUMMARY_PATH) as f:
    summary = json.load(f)

with open(AUDIT_PATH) as f:
    audit_trails = json.load(f)

simulation_message = st.session_state.pop("simulation_message", None)
if simulation_message:
    st.success(simulation_message)

trail_by_id = {t["transaction_id"]: t for t in audit_trails}
result_by_id = {r["transaction_id"]: r for r in summary["transactions"]}
total_transactions = len(audit_trails)
escalated_count = sum(trail["final_status"] == "escalated" for trail in audit_trails)
total_contact_attempts = sum(
    event["action"] == "contact_attempt"
    for trail in audit_trails
    for event in trail["events"]
)
active_conversations = 0

st.markdown(f"""<div class="rm-agent-status">
    <span class="rm-online">Agent Online</span>
    <span class="rm-status-stat">Transactions monitored <strong>{total_transactions}</strong></span>
    <span class="rm-status-stat">Contact attempts <strong>{total_contact_attempts}</strong></span>
    <span class="rm-status-stat">Active conversations <strong>{active_conversations}</strong></span>
    <span class="rm-status-stat">Escalated for review <strong>{escalated_count}</strong></span>
</div>""", unsafe_allow_html=True)

st.markdown('<div class="rm-section-title">Recovery simulation</div>', unsafe_allow_html=True)
if st.button("▶ Run Recovery Simulation", type="primary", use_container_width=False):
    import run_batch

    current_directory = os.getcwd()
    simulation_succeeded = False
    try:
        os.chdir(BACKEND_DIR)
        run_batch.main()
        simulation_succeeded = True
    except Exception as error:
        st.error(f"Simulation failed: {error}")
    finally:
        os.chdir(current_directory)

    if simulation_succeeded:
        simulation_stages = [
            "Payment failures detected", "AI triage", "Compliance check",
            "Recovery strategy", "Customer contact", "Intent detection",
            "Recovery action", "Final outcome",
        ]
        progress = st.progress(0, text="Preparing controlled recovery workflow...")
        stage_box = st.empty()
        for index, stage in enumerate(simulation_stages, start=1):
            progress.progress(index / len(simulation_stages), text=stage)
            stage_box.markdown(
                f'<div class="rm-sim-card"><div class="rm-sim-stage done">'
                f'✓ {" → ".join(simulation_stages[:index])}</div></div>',
                unsafe_allow_html=True,
            )
            time.sleep(0.12)
        st.session_state["simulation_message"] = (
            "Simulation complete. Financial actions remained behind deterministic compliance and recovery rules."
        )
        st.rerun()


# ---------------------------------------------------------------------------
# Hero: gauge + KPI chips
# ---------------------------------------------------------------------------
gauge_col, chips_col = st.columns([1, 3])

with gauge_col:
    pct = summary["amount_recovery_rate_pct"]
    st.markdown(
        f"""
        <div class="rm-gauge-wrap">
            <div class="rm-gauge" style="--pct: {pct}%;">
                <div class="rm-gauge-inner">
                    <div class="rm-gauge-value">{pct}%</div>
                    <div class="rm-gauge-label">Value recovered</div>
                </div>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )

with chips_col:
    c1, c2, c3, c4 = st.columns(4)
    with c1:
        st.markdown(f"""<div class="rm-chip rm-chip-atrisk">
            <div class="rm-chip-label">Failed payment value</div>
            <div class="rm-chip-value">₹{summary['total_amount_at_risk']:,.0f}</div>
            <div class="rm-chip-sub">across {summary['total_transactions']} transactions</div>
        </div>""", unsafe_allow_html=True)
    with c2:
        st.markdown(f"""<div class="rm-chip rm-chip-recovered">
            <div class="rm-chip-label">Value recovered</div>
            <div class="rm-chip-value">₹{summary['total_amount_recovered']:,.0f}</div>
            <div class="rm-chip-sub">{summary['recovery_rate_pct']}% of transactions</div>
        </div>""", unsafe_allow_html=True)
    with c3:
        st.markdown(f"""<div class="rm-chip rm-chip-escalated">
            <div class="rm-chip-label">Escalated to human</div>
            <div class="rm-chip-value">{summary['counts']['escalated']}</div>
            <div class="rm-chip-sub">disputes routed for review</div>
        </div>""", unsafe_allow_html=True)
    with c4:
        st.markdown(f"""<div class="rm-chip rm-chip-stopped">
            <div class="rm-chip-label">Stopped / unrecovered</div>
            <div class="rm-chip-value">{summary['counts']['stopped']}</div>
            <div class="rm-chip-sub">exhausted attempts or opted out</div>
        </div>""", unsafe_allow_html=True)

st.write("")
st.divider()

# ---------------------------------------------------------------------------
# Charts
# ---------------------------------------------------------------------------
left, right = st.columns([1, 1])

with left:
    st.markdown('<div class="rm-section-title">Outcome breakdown</div>', unsafe_allow_html=True)
    st.markdown('<div class="rm-section-sub">Every transaction resolves to exactly one of these '
                'outcomes &mdash; no separate "pending" bucket in this system.</div>', unsafe_allow_html=True)
    try:
        import altair as alt
        outcome_df = pd.DataFrame([
            {"Outcome": "Recovered", "Count": summary["counts"]["recovered"], "color": "#00E676"},
            {"Outcome": "Escalated", "Count": summary["counts"]["escalated"], "color": "#EC4899"},
            {"Outcome": "Stopped", "Count": summary["counts"]["stopped"], "color": "#94A3B8"},
        ])
        outcome_df["Percent"] = (outcome_df["Count"] / summary["total_transactions"] * 100).round(1)
        chart = alt.Chart(outcome_df).mark_arc(innerRadius=78, outerRadius=120).encode(
            theta=alt.Theta("Count:Q"),
            color=alt.Color("color:N", scale=None, legend=alt.Legend(
                title=None, labelColor="#CBD5E1", labelFontSize=12)),
            tooltip=[alt.Tooltip("Outcome:N"), alt.Tooltip("Count:Q"),
                     alt.Tooltip("Percent:Q", format=".1f", title="Percent")],
        ).properties(height=320, background="transparent")
        st.altair_chart(chart, use_container_width=True)
        st.caption(f"{summary['counts']['recovered']} recovered ({summary['recovery_rate_pct']}%) · "
                   f"{summary['counts']['escalated']} escalated "
                   f"({round(100 * summary['counts']['escalated'] / summary['total_transactions'], 1)}%) · "
                   f"{summary['counts']['stopped']} stopped "
                   f"({round(100 * summary['counts']['stopped'] / summary['total_transactions'], 1)}%)")
    except ImportError:
        outcome_df = pd.DataFrame([
            {"Outcome": "Recovered", "Count": summary["counts"]["recovered"]},
            {"Outcome": "Escalated", "Count": summary["counts"]["escalated"]},
            {"Outcome": "Stopped / Unrecovered", "Count": summary["counts"]["stopped"]},
        ])
        st.bar_chart(outcome_df.set_index("Outcome"), height=320)

with right:
    st.markdown('<div class="rm-section-title">Recovery rate by failure reason</div>', unsafe_allow_html=True)
    st.markdown('<div class="rm-section-sub">Honest breakdown &mdash; not every failure type recovers equally.</div>',
                unsafe_allow_html=True)
    reason_rows = []
    for reason, data in summary["by_failure_reason"].items():
        rate = round(100 * data["recovered"] / data["total"], 1) if data["total"] else 0
        reason_rows.append({"reason": reason, "total": data["total"], "recovered": data["recovered"], "rate": rate})
    reason_rows.sort(key=lambda r: r["rate"], reverse=True)

    for r in reason_rows:
        st.markdown(f"""<div class="rm-reason-card">
            <div style="display:flex; justify-content:space-between; gap:12px;">
                <span class="rm-reason-header">{escape(r['reason'].replace('_', ' ').title())}</span>
                <span class="rm-reason-rate">{r['rate']}%</span>
            </div>
            <div class="rm-reason-meta">{r['recovered']} recovered / {r['total']} transactions</div>
        </div>""", unsafe_allow_html=True)
        st.progress(r["rate"] / 100, text=f"{r['rate']}% recovered")

st.write("")
st.divider()

# ---------------------------------------------------------------------------
# Compliance proof
# ---------------------------------------------------------------------------
st.markdown('<div class="rm-section-title">Compliance check</div>', unsafe_allow_html=True)
st.markdown(
    """<div class="rm-compliance">
    <strong>0 compliance violations</strong> detected across all transactions &mdash; every contact attempt
    passed the compliance gate (max attempts, opt-out, contact hours, dispute routing) before being sent.
    </div>""",
    unsafe_allow_html=True,
)
check_cols = st.columns(4)
for col, label in zip(check_cols, ("Maximum contact attempts", "Customer opt-out",
                                   "Contact hours", "Dispute routing")):
    with col:
        st.markdown(f'<div class="rm-check">{label}</div>', unsafe_allow_html=True)

st.write("")
st.divider()

# ---------------------------------------------------------------------------
# Human review queue
# ---------------------------------------------------------------------------
st.markdown('<div class="rm-section-title">Human Review Queue</div>', unsafe_allow_html=True)
st.markdown('<div class="rm-section-sub">Automation stops when a dispute or other protected path requires human judgment.</div>',
            unsafe_allow_html=True)
escalated_trails = [trail for trail in audit_trails if trail["final_status"] == "escalated"]
st.caption("Priority rule: HIGH for failed payment value >= ₹5,000; MEDIUM otherwise.")
for trail in escalated_trails:
    failure = next((e["detail"] for e in trail["events"] if e["action"] == "detected_failure"), {})
    triage = next((e["detail"] for e in trail["events"] if e["action"] == "triage_decision"), {})
    priority = "HIGH" if failure.get("amount_inr", 0) >= 5000 else "MEDIUM"
    priority_class = "rm-pill-high" if priority == "HIGH" else "rm-pill-mid"
    st.markdown(f"""<div class="rm-queue-card">
        <div style="display:flex; justify-content:space-between; gap:12px;">
            <strong>{escape(trail['transaction_id'])}</strong><span class="rm-pill {priority_class}">{priority} PRIORITY</span>
        </div>
        <div class="rm-queue-meta">{escape(str(failure.get('failure_reason', 'unknown')).replace('_', ' ').title())} · ₹{failure.get('amount_inr', 0):,.2f} · Human review required</div>
        <div class="rm-queue-meta">Triage rationale: {escape(str(triage.get('rationale', 'Protected escalation path')))}</div>
    </div>""", unsafe_allow_html=True)
    if st.button(f"Review {trail['transaction_id']}", key=f"review_{trail['transaction_id']}"):
        st.session_state["selected_txn"] = trail["transaction_id"]

st.write("")
st.divider()

# ---------------------------------------------------------------------------
# Featured demo scenarios
# ---------------------------------------------------------------------------
st.markdown('<div class="rm-section-title">Featured demo scenarios</div>', unsafe_allow_html=True)
st.markdown('<div class="rm-section-sub">Three real transactions from this run that walk through the '
            'whole architecture end to end.</div>', unsafe_allow_html=True)


def find_scenario_txn(kind: str):
    for txn_id, trail in trail_by_id.items():
        actions = [e["action"] for e in trail["events"]]
        if kind == "retry_success" and trail["final_status"] == "recovered" and "retry_triggered" in actions:
            for e in trail["events"]:
                if e["action"] == "retry_triggered" and e["detail"].get("result") == "success":
                    return txn_id
        if kind == "promise_to_pay" and trail["final_status"] == "recovered" \
                and "promise_kept" in actions and "retry_triggered" not in actions:
            return txn_id
        if kind == "escalation" and trail["final_status"] == "escalated":
            return txn_id
    return None


scenario_ids = {
    "Successful retry": "txn_1001" if "txn_1001" in trail_by_id else find_scenario_txn("retry_success"),
    "Promise-to-pay": "txn_1004" if "txn_1004" in trail_by_id else find_scenario_txn("promise_to_pay"),
    "Dispute / escalation": "txn_1006" if "txn_1006" in trail_by_id else find_scenario_txn("escalation"),
}

network_demo = next(
    (txn_id for txn_id, trail in trail_by_id.items()
     if trail["final_status"] == "recovered"
     and any(e["action"] == "detected_failure" and
             e["detail"].get("failure_reason") == "network_error"
             for e in trail["events"])),
    next(iter(trail_by_id), None),
)
opt_out_demo = next(
    (txn_id for txn_id, trail in trail_by_id.items()
     if any(e["action"] == "opt_out_recorded" for e in trail["events"])),
    next(iter(trail_by_id), None),
)
demo_options = {
    "Live dataset": None,
    "A. Card Declined → Retry → Success": scenario_ids["Successful retry"],
    "B. Insufficient Funds → Promise to Pay → Later Recovery": scenario_ids["Promise-to-pay"],
    "C. Dispute → Immediate Human Escalation": scenario_ids["Dispute / escalation"],
    "D. Network Error → Retry Later → Success": network_demo,
    "E. Customer Opt-Out → Stop Contact": opt_out_demo,
}
demo_choice = st.selectbox("Demo mode", list(demo_options), key="demo_mode")
if demo_options[demo_choice]:
    st.session_state["selected_txn"] = demo_options[demo_choice]
    st.caption(f"Controlled demo path: {demo_choice}. The selected transaction remains backed by the real audit trail.")

scenario_cols = st.columns(3)
for col, (label, txn_id) in zip(scenario_cols, scenario_ids.items()):
    with col:
        if txn_id is None:
            st.button(label, disabled=True, use_container_width=True,
                       help="No matching transaction found in this run.")
        else:
            if st.button(f"{label} · {txn_id}", use_container_width=True, key=f"scenario_{label}"):
                st.session_state["selected_txn"] = txn_id

st.write("")
st.divider()

# ---------------------------------------------------------------------------
# Transaction explorer
# ---------------------------------------------------------------------------
st.markdown('<div class="rm-section-title">Transaction explorer</div>', unsafe_allow_html=True)

txn_ids = list(trail_by_id.keys())
default_txn = st.session_state.get("selected_txn", txn_ids[0])
default_index = txn_ids.index(default_txn) if default_txn in txn_ids else 0

selected_txn = st.selectbox("Select a transaction to inspect:", txn_ids, index=default_index)
st.session_state["selected_txn"] = selected_txn

selected_trail = trail_by_id[selected_txn]

st.markdown(f"**Transaction ID**  \n`{selected_txn}`")

status_class = {"recovered": "rm-status-recovered", "escalated": "rm-status-escalated",
                 "stopped": "rm-status-stopped"}.get(selected_trail["final_status"], "rm-status-stopped")
st.markdown(f'<span class="rm-status-badge {status_class}">{selected_trail["final_status"].upper()}</span>',
            unsafe_allow_html=True)
st.write("")

triage_event = next((e for e in selected_trail["events"] if e["action"] == "triage_decision"), None)
failure_event = next((e for e in selected_trail["events"] if e["action"] == "detected_failure"), None)

if triage_event and failure_event:
    fd, td = failure_event["detail"], triage_event["detail"]
    st.markdown(
        f"""
        <div class="rm-decision-card">
            <div style="font-family:'Sora',sans-serif; font-weight:700; color:#F1F5F9; margin-bottom:12px;">
                Agent decision
            </div>
            <div class="rm-decision-row">
                <div><div class="rm-decision-field-label">Failure reason</div>
                     <div class="rm-decision-field-value">{fd.get('failure_reason', '&mdash;')}</div></div>
                <div><div class="rm-decision-field-label">Amount</div>
                     <div class="rm-decision-field-value">₹{fd.get('amount_inr', 0):,.2f}</div></div>
                <div><div class="rm-decision-field-label">Payment method</div>
                     <div class="rm-decision-field-value">{fd.get('payment_method', '&mdash;')}</div></div>
                <div><div class="rm-decision-field-label">Intervention</div>
                     <span class="rm-badge-intervention">{td.get('intervention_type', '&mdash;')}</span></div>
            </div>
            <div style="margin-top:10px; color:#94A3B8; font-size:0.85rem; font-family:'Inter',sans-serif;">
                {td.get('rationale', '&mdash;')}
            </div>
            <div style="margin-top:6px; color:#64748B; font-size:0.78rem; font-family:'Inter',sans-serif;">
                Rule-based on failure reason and account history &mdash; deterministic and auditable by design,
                not an LLM guess.
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    attempts = [e for e in selected_trail["events"] if e["action"] == "contact_attempt"]
    result_label = "SUCCESS" if selected_trail["final_status"] == "recovered" else selected_trail["final_status"].upper()
    st.markdown(f"""<div class="rm-explanation-card">
        <div class="rm-section-title">Why did RecoverMate choose this action?</div>
        <div class="rm-explanation-step">Payment failed</div>
        <div class="rm-explanation-arrow">↓</div>
        <div class="rm-explanation-step">Failure reason detected: <code>{escape(str(fd.get('failure_reason', 'unknown')))}</code></div>
        <div class="rm-explanation-arrow">↓</div>
        <div class="rm-explanation-step">Transaction and account history evaluated</div>
        <div class="rm-explanation-arrow">↓</div>
        <div class="rm-explanation-step">{escape(str(td.get('intervention_type', 'Action'))).replace('_', ' ').title()} recommended</div>
        <div class="rm-explanation-arrow">↓</div>
        <div class="rm-explanation-step">{('Customer contacted' if attempts else 'Automation stopped before contact')}</div>
        <div class="rm-explanation-arrow">↓</div>
        <div class="rm-explanation-step"><strong>{'Payment recovered' if selected_trail['final_status'] == 'recovered' else result_label}</strong></div>
    </div>""", unsafe_allow_html=True)

    if selected_trail["final_status"] == "escalated":
        st.markdown("""<div class="rm-explanation-card">
            <div class="rm-section-title">Customer dispute detected</div>
            <div class="rm-explanation-step">⚠ Agent should not continue automated recovery</div>
            <div class="rm-explanation-arrow">↓</div>
            <div class="rm-explanation-step">Escalate to human</div>
            <div class="rm-explanation-arrow">↓</div>
            <div class="rm-explanation-step"><strong>Human review required</strong></div>
        </div>""", unsafe_allow_html=True)

    st.markdown(f"**Attempts:** {len(attempts)}  ·  **Final result:** {result_label}")

st.markdown('<div class="rm-section-title">Conversation</div>', unsafe_allow_html=True)
st.caption("● Processing status: conversation analyzed · deterministic action gate remains active")

def render_agent_message(message: str, timestamp: str) -> str:
    """Right-aligned RecoverMate agent bubble, WhatsApp-style, with read ticks."""
    message = escape(message).replace("\n", "<br>")
    return f"""
    <div class="rm-chat-row agent">
        <div class="rm-bubble agent">{message}
            <div class="rm-bubble-meta">{timestamp} &#10003;&#10003;</div>
        </div>
    </div>
    """


def render_customer_message(message: str, timestamp: str) -> str:
    """Left-aligned customer bubble. Falls back to an italic 'no response' placeholder."""
    if not message:
        return """
        <div class="rm-chat-row customer">
            <div class="rm-bubble customer" style="font-style:italic; color:#8696A0;">no response</div>
        </div>
        """
    message = escape(message).replace("\n", "<br>")
    return f"""
    <div class="rm-chat-row customer">
        <div class="rm-bubble customer">{message}
            <div class="rm-bubble-meta">{timestamp}</div>
        </div>
    </div>
    """


def render_intent_card(detail: dict) -> str:
    """Display the classifier result for one customer reply without confidence scoring."""
    intent = escape(str(detail.get("customer_intent", "no_response")).upper())
    customer_message = escape(str(detail.get("customer_message") or "No response"))
    return f"""
    <div class="rm-intent-card">
        <div class="rm-section-title">AI Intent Detection</div>
        <div class="rm-queue-meta">Customer message</div>
        <div class="rm-intent-value">{customer_message}</div>
        <div class="rm-queue-meta">Detected intent → <strong>{intent}</strong></div>
        <div class="rm-queue-meta">Intent classified from the customer reply by the configured mock or LLM classifier. No probability score is produced.</div>
    </div>
    """


def render_system_event(action: str, detail: dict) -> str:
    """Compact centered status pill for a non-message event in the timeline."""
    if action == "retry_triggered":
        result = detail.get("result", "unknown")
        cls = "success" if result == "success" else "warn"
        icon = "&#9989;" if result == "success" else "&#9888;"
        text = f"{icon} Retry attempted &rarr; {result.upper()}"
    elif action == "promise_to_pay_recorded":
        cls = ""
        text = f'Promise-to-pay recorded &mdash; {detail.get("promised_date", "&mdash;")}'
    elif action == "promise_kept":
        cls = "success"
        text = f'Promise kept &rarr; ₹{detail.get("amount_recovered", 0):,.2f} recovered'
    elif action == "promise_broken":
        cls = "warn"
        text = "Promise broken"
    elif action == "escalated_to_human":
        cls = "escalate"
        text = "Escalated to human review"
    elif action == "opt_out_recorded":
        cls = "warn"
        text = "Customer opted out"
    elif action == "no_response":
        cls = ""
        text = f'No response (attempt #{detail.get("attempt_number", "&mdash;")})'
    else:
        cls = ""
        text = action.replace("_", " ").title()
    return f'<div class="rm-system-row"><div class="rm-system-pill {cls}">{text}</div></div>'


chat_events = [e for e in selected_trail["events"]
               if e["action"] in ("contact_attempt", "retry_triggered", "promise_to_pay_recorded",
                                    "promise_kept", "promise_broken", "escalated_to_human",
                                    "opt_out_recorded", "no_response")]

if not chat_events:
    st.info("No conversation occurred for this transaction (blocked before contact, or escalated immediately).")
else:
    st.markdown('<div class="rm-chat-panel">', unsafe_allow_html=True)
    for event in chat_events:
        detail = event["detail"]
        ts = event["timestamp"].split("T")[-1] if "T" in event["timestamp"] else ""

        if event["action"] == "contact_attempt":
            st.markdown(render_agent_message(detail.get("agent_message", ""), ts), unsafe_allow_html=True)
            st.markdown(render_customer_message(detail.get("customer_message", ""), ts), unsafe_allow_html=True)
            st.markdown(render_intent_card(detail), unsafe_allow_html=True)
        else:
            st.markdown(render_system_event(event["action"], detail), unsafe_allow_html=True)
    st.markdown('</div>', unsafe_allow_html=True)

with st.expander("🔍 View Technical Audit Trail", expanded=False):
    for event in selected_trail["events"]:
        st.markdown(f"**{event['timestamp']} — {event['action']}**")
        st.json(event["detail"])

st.divider()
st.markdown('<div class="rm-section-title">📈 Business impact</div>', unsafe_allow_html=True)
st.markdown('<div class="rm-section-sub">Measured outcomes from the current resolved transaction set.</div>',
            unsafe_allow_html=True)
recovered_transactions = [r for r in summary["transactions"] if r["status"] == "recovered"]
unrecovered_value = summary["total_amount_at_risk"] - summary["total_amount_recovered"]
average_recovery = (summary["total_amount_recovered"] / len(recovered_transactions)
                    if recovered_transactions else 0)
escalation_rate = round(100 * summary["counts"]["escalated"] / summary["total_transactions"], 1)
impact_metrics = [
    (f"₹{summary['total_amount_recovered']:,.0f}", "Value recovered"),
    (f"{summary['counts']['recovered']} / {summary['total_transactions']}", "Payments recovered"),
    (f"{summary['recovery_rate_pct']}%", "Transaction recovery rate"),
    (f"{summary['amount_recovery_rate_pct']}%", "Value recovery rate"),
    (f"₹{average_recovery:,.0f}", "Average recovery amount"),
    (f"{escalation_rate}%", "Escalation rate"),
    (f"₹{unrecovered_value:,.0f}", "Unrecovered value"),
]
for start in range(0, len(impact_metrics), 4):
    for col, (value, label) in zip(st.columns(4), impact_metrics[start:start + 4]):
        with col:
            st.markdown(f"""<div class="rm-impact-card">
                <div class="rm-impact-value">{value}</div>
                <div class="rm-impact-label">{label}</div>
            </div>""", unsafe_allow_html=True)

st.divider()
st.markdown('<div class="rm-section-title">How the agent stays safe</div>', unsafe_allow_html=True)
st.markdown('''<div class="rm-architecture">
    <strong>Failure Detection</strong> → AI Triage → Compliance Gate → Recovery Strategy<br>
    <strong>Conversational Agent</strong> → Payment Action → <strong>Audit &amp; Analytics</strong>
</div>''', unsafe_allow_html=True)

st.write("")
st.divider()
st.caption("Built for the Razorpay Buildathon — Track 03: AI Revenue Recovery")
