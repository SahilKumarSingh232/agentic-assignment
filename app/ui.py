from __future__ import annotations

import requests
import streamlit as st

from app.config import setting

API = setting("APP_BASE_URL", "http://localhost:8000").rstrip("/")

st.set_page_config(page_title="Campus Atlas Helpdesk", page_icon="🧭", layout="wide", initial_sidebar_state="collapsed")

st.markdown(
    """
    <style>
    @import url('https://fonts.googleapis.com/css2?family=DM+Mono:wght@400;500&family=DM+Sans:wght@400;500;600;700&family=Manrope:wght@400;500;600;700;800&display=swap');
    :root{--ink:#18362d;--muted:#708077;--forest:#174c3d;--leaf:#30725c;--lime:#d6e5a8;--gold:#e6b85c;--paper:#f4f3ec;--line:#e3e6dc}
    .stApp{background:radial-gradient(circle at 88% 7%,rgba(214,229,168,.28),transparent 23%),var(--paper);color:var(--ink);font-family:'DM Sans',sans-serif}
    [data-testid="stHeader"]{background:transparent}
    .block-container{max-width:1280px;padding:1.2rem 2rem 4rem}
    h1,h2,h3{font-family:'Manrope',sans-serif!important;color:var(--ink)!important;letter-spacing:-.04em}
    p,label{color:#40584e}
    [data-testid="stTabs"] [role="tablist"]{gap:.5rem;border-bottom:1px solid #d8ded3}
    [data-testid="stTabs"] button[role="tab"]{padding:.8rem 1rem;color:#708077;font-weight:700}
    [data-testid="stTabs"] button[role="tab"][aria-selected="true"]{color:var(--forest);border-bottom:3px solid #c69a40;background:rgba(214,229,168,.18)}
    [data-testid="stTextInput"] input,[data-testid="stTextArea"] textarea{background:#fff;color:var(--ink);border:1px solid #d5ddd2;border-radius:11px;font-size:1rem}
    [data-testid="stTextInput"] input:focus,[data-testid="stTextArea"] textarea:focus{border-color:var(--leaf);box-shadow:0 0 0 3px rgba(48,114,92,.13)}
    [data-testid="stForm"]{padding:1.25rem 1.35rem .8rem;background:#fff;border:1px solid var(--line)!important;border-radius:18px!important;box-shadow:0 12px 32px rgba(34,60,48,.07)}
    .stButton button,.stFormSubmitButton button{min-height:2.8rem;border-radius:10px;border:1px solid var(--forest);background:var(--forest);color:#fff;font-weight:750;box-shadow:0 4px 0 rgba(198,154,64,.28);transition:transform .18s ease,box-shadow .18s ease}
    .stButton button p,.stFormSubmitButton button p{color:#fff!important}
    .stButton button:hover,.stFormSubmitButton button:hover{transform:translateY(-2px);box-shadow:0 7px 0 rgba(198,154,64,.35);border-color:#c69a40}
    .hero{position:relative;min-height:305px;display:flex;align-items:center;padding:2.5rem 3rem;margin:.25rem 0 1.5rem;overflow:hidden;border-radius:25px;background:linear-gradient(112deg,#153e33 0%,#1b5543 62%,#41745a 100%);box-shadow:0 22px 45px rgba(34,60,48,.17);isolation:isolate}
    .hero-copy{position:relative;z-index:3;max-width:650px}
    .hero-tag{display:inline-flex;align-items:center;gap:.5rem;padding:.42rem .7rem;border:1px solid rgba(214,229,168,.4);border-radius:99px;color:#e2edc4;background:rgba(214,229,168,.08);font:500 .65rem 'DM Mono',monospace;letter-spacing:.12em;text-transform:uppercase}
    .hero-dot{width:7px;height:7px;border-radius:50%;background:#d6e5a8;box-shadow:0 0 12px #d6e5a8;animation:pulse 1.8s ease-in-out infinite}
    .hero h1{margin:1rem 0 .7rem;color:#fff!important;font-size:clamp(2.4rem,4.5vw,4rem);line-height:1.02;max-width:620px}
    .hero h1 span{color:#e6c46e}
    .hero p{max-width:550px;color:#d6e5dc;font-size:1rem;line-height:1.65}
    .hero-note{margin-top:.9rem;color:#c1d2c5;font: .62rem 'DM Mono',monospace;letter-spacing:.12em;text-transform:uppercase}
    .orbit-scene{position:absolute;right:1.5%;top:0;width:420px;height:100%;perspective:900px;z-index:1}
    .orbit-scene svg{position:absolute;width:100%;height:100%;overflow:visible}
    .orbit-ring{fill:none;stroke:rgba(214,229,168,.42);stroke-width:1.2;stroke-dasharray:3 7;transform-origin:210px 155px;animation:spin 30s linear infinite}
    .compass{transform-origin:210px 155px;animation:float 5s ease-in-out infinite;filter:drop-shadow(0 20px 18px rgba(7,12,35,.3))}
    .orbit-node{animation:blink 2.5s ease-in-out infinite alternate}
    .agent-chip{position:absolute;padding:.52rem .7rem;border:1px solid rgba(255,255,255,.27);border-radius:9px;color:#edf1ff;background:rgba(255,255,255,.11);backdrop-filter:blur(8px);font:500 .58rem 'DM Mono',monospace;letter-spacing:.06em;box-shadow:0 10px 26px rgba(8,13,36,.2);animation:chip-float 4s ease-in-out infinite}
    .chip-a{right:54px;top:44px}.chip-b{right:8px;top:154px;animation-delay:.5s}.chip-c{right:108px;bottom:31px;animation-delay:1s}
    .metric-row{display:grid;grid-template-columns:repeat(3,1fr);gap:.9rem;margin:0 0 1.5rem}
    .metric{display:flex;align-items:center;gap:.8rem;padding:.85rem 1rem;background:#fff;border:1px solid var(--line);border-radius:13px;box-shadow:0 7px 20px rgba(38,51,79,.045)}
    .metric-icon{display:grid;place-items:center;width:39px;height:39px;border-radius:11px;background:#edf1e3;color:var(--forest);font-size:1.1rem}
    .metric strong{display:block;color:var(--ink);font-size:.82rem}.metric small{color:var(--muted);font-size:.68rem}
    .section-kicker{margin:.4rem 0 .8rem;color:var(--muted);font:500 .66rem 'DM Mono',monospace;letter-spacing:.14em;text-transform:uppercase}
    .answer-label{color:var(--leaf);font:500 .68rem 'DM Mono',monospace;letter-spacing:.12em;text-transform:uppercase}
    .status-pill{display:inline-block;padding:.35rem .6rem;border:1px solid rgba(48,114,92,.28);border-radius:99px;background:rgba(214,229,168,.3);color:#245c49;font:500 .64rem 'DM Mono',monospace;text-transform:uppercase}
    @keyframes pulse{50%{opacity:.5;transform:scale(.8)}}
    @keyframes spin{to{transform:rotate(360deg)}}
    @keyframes float{0%,100%{transform:translateY(0) rotate(-2deg)}50%{transform:translateY(-9px) rotate(2deg)}}
    @keyframes blink{to{opacity:.3;transform:scale(.7)}}
    @keyframes chip-float{0%,100%{transform:translateY(0)}50%{transform:translateY(-6px)}}
    @media(max-width:850px){.block-container{padding:1rem 1rem 3rem}.hero{padding:2rem 1.4rem;min-height:320px}.orbit-scene{right:-50px;opacity:.55}.hero-copy{max-width:100%}.hero h1{font-size:2.5rem}.metric-row{grid-template-columns:1fr}}
    @media(max-width:600px){.orbit-scene{right:-150px;opacity:.32}.hero{min-height:300px}.hero p{max-width:90%}}
    @media(prefers-reduced-motion:reduce){*,*:before,*:after{animation-duration:.01ms!important;animation-iteration-count:1!important;scroll-behavior:auto!important;transition-duration:.01ms!important}}
    </style>
    """,
    unsafe_allow_html=True,
)


def service_state() -> tuple[bool, int]:
    try:
        requests.get(f"{API}/health", timeout=2).raise_for_status()
        items = requests.get(f"{API}/requests", params={"status": "pending_approval", "limit": 200}, timeout=3)
        items.raise_for_status()
        return True, len(items.json())
    except requests.RequestException:
        return False, 0


api_online, pending_count = service_state()
status = "ALL SYSTEMS LIVE" if api_online else "API CONNECTION NEEDED"

st.markdown(
    f"""
    <section class="hero">
      <div class="hero-copy">
        <div class="hero-tag"><span class="hero-dot"></span>{status}</div>
        <h1>Your campus, made<br><span>easier to navigate.</span></h1>
        <p>Ask about attendance, exams, fees, or library rules. Three specialist agents check the supplied documents and show you their sources.</p>
        <div class="hero-note">Campus Atlas / Student services</div>
      </div>
      <div class="orbit-scene" aria-hidden="true">
        <svg viewBox="0 0 420 310">
          <ellipse class="orbit-ring" cx="210" cy="155" rx="173" ry="72" transform="rotate(-18 210 155)"/>
          <circle class="orbit-node" cx="59" cy="120" r="4" fill="#d6e5a8"/><circle class="orbit-node" cx="343" cy="89" r="3" fill="#e6b85c" style="animation-delay:.8s"/><circle class="orbit-node" cx="300" cy="250" r="3" fill="#c1d2c5" style="animation-delay:1.4s"/>
          <g class="compass">
            <circle cx="210" cy="155" r="66" fill="#eaf0df" opacity=".1" stroke="#d6e5a8" stroke-opacity=".6"/>
            <circle cx="210" cy="155" r="49" fill="#f4f3ec" stroke="#d6e5a8" stroke-width="1.5"/>
            <path d="M210 116l11 34-11 44-11-44z" fill="#30725c"/><path d="M210 116l11 34-11-7z" fill="#e6b85c"/>
            <circle cx="210" cy="155" r="6" fill="#18243d" stroke="#fff" stroke-width="2"/>
            <text x="210" y="101" text-anchor="middle" fill="#e2edc4" font-size="8" font-family="DM Mono,monospace" letter-spacing="2">CAMPUS ATLAS</text>
            <text x="210" y="222" text-anchor="middle" fill="#d6e5dc" font-size="7" font-family="DM Mono,monospace" letter-spacing="1">EVIDENCE / REVIEW / ANSWER</text>
          </g>
        </svg>
        <div class="agent-chip chip-a">01 / ENQUIRY</div><div class="agent-chip chip-b">02 / POLICY</div><div class="agent-chip chip-c">03 / REVIEW</div>
      </div>
    </section>
    """,
    unsafe_allow_html=True,
)

st.markdown(
    f"""
    <div class="metric-row">
      <div class="metric"><span class="metric-icon">✦</span><div><strong>Three-agent review</strong><small>Enquiry, Policy, Reviewer</small></div></div>
      <div class="metric"><span class="metric-icon">⌕</span><div><strong>Document citations</strong><small>Source section shown in each draft</small></div></div>
      <div class="metric"><span class="metric-icon">◎</span><div><strong>{pending_count} waiting for staff</strong><small>Email only after approval</small></div></div>
    </div>
    """,
    unsafe_allow_html=True,
)

tab_ask, tab_review = st.tabs(["🧭  Ask the helpdesk", "✦  Staff review"])

with tab_ask:
    st.markdown('<div class="section-kicker">Choose an example or type your own question</div>', unsafe_allow_html=True)
    sample_a, sample_b, sample_c = st.columns(3)
    if sample_a.button("📚  Library borrowing", use_container_width=True, key="fresh_sample_library"):
        st.session_state["fresh_question"] = "How many books can I borrow from the library?"
        st.session_state.pop("fresh_response", None)
    if sample_b.button("🗓️  Exam timetable", use_container_width=True, key="fresh_sample_exam"):
        st.session_state["fresh_question"] = "Where can I find my exam timetable?"
        st.session_state.pop("fresh_response", None)
    if sample_c.button("🧾  Fee payment", use_container_width=True, key="fresh_sample_fees"):
        st.session_state["fresh_question"] = "Where do I check fee payment dates?"
        st.session_state.pop("fresh_response", None)

    with st.form("fresh_enquiry_form", border=True):
        student_id = st.text_input("Student ID", value="demo-student", key="fresh_student_id", help="Keep demo-student or type any example ID, such as STU-001.")
        st.caption("Click the ID field to replace the example. The ID is only used to label this demo request.")
        question = st.text_area(
            "What would you like to know?",
            placeholder="Example: How many books can I borrow from the library?",
            height=110,
            key="fresh_question",
        )
        submitted = st.form_submit_button("✦  Find my answer", type="primary", use_container_width=True)

    if submitted:
        st.session_state.pop("fresh_response", None)
        if not question.strip():
            st.error("Type a question or select an example above.")
        elif not api_online:
            st.error("The API is offline. Run Start Campus Helpdesk.bat and refresh this page.")
        else:
            try:
                with st.spinner("The three local agents are checking the documents. This may take up to two minutes; keep this page open…"):
                    response = requests.post(
                        f"{API}/ask",
                        json={"question": question.strip(), "student_id": student_id.strip() or "anonymous"},
                        timeout=300,
                    )
                    response.raise_for_status()
                    st.session_state["fresh_response"] = response.json()
            except requests.RequestException as exc:
                detail = exc.response.text if exc.response is not None else str(exc)
                st.error(f"The backend could not finish this question: {detail}")

    if st.session_state.get("fresh_response"):
        item = st.session_state["fresh_response"]
        st.markdown('<div class="section-kicker">Your grounded response</div>', unsafe_allow_html=True)
        with st.container(border=True):
            st.markdown('<span class="answer-label">✦  Draft answer</span>', unsafe_allow_html=True)
            st.markdown(item["answer"])
            st.markdown(f'<span class="status-pill">{item["status"].replace("_", " ")}</span>', unsafe_allow_html=True)
            st.caption(f"Request ID: {item['request_id']}")
            if item.get("needs_escalation"):
                st.warning(f"Staff clarification required: {item.get('escalation_reason', '')}")
        with st.expander("See the agent workflow"):
            for trace in item.get("trace", []):
                st.write(f"• {trace}")

with tab_review:
    st.markdown('<div class="section-kicker">Approve or reject a draft before any email is sent</div>', unsafe_allow_html=True)
    reviewer = st.text_input("Staff reviewer name", key="fresh_reviewer", placeholder="Example: A. Sharma")
    if not api_online:
        st.error("The API is offline. Start the helpdesk services and refresh.")
    else:
        try:
            response = requests.get(f"{API}/requests", params={"status": "pending_approval", "limit": 100}, timeout=5)
            response.raise_for_status()
            pending = response.json()
        except requests.RequestException as exc:
            pending = []
            st.error(f"Could not load the staff queue: {exc}")
        if not pending:
            st.info("There are no drafts waiting for staff review.")
        for item in pending:
            with st.container(border=True):
                st.markdown(f"**Student question**  \n{item['question']}")
                st.markdown(item["answer"])
                st.caption("Sources: " + ("; ".join(item["citations"]) or "None retrieved"))
                if item["needs_escalation"]:
                    st.warning(item["escalation_reason"] or "Staff clarification is required.")
                with st.form(f"fresh_review_{item['id']}"):
                    notes = st.text_input("Review note", key=f"fresh_notes_{item['id']}")
                    approve_col, reject_col = st.columns(2)
                    approve = approve_col.form_submit_button("Approve", use_container_width=True)
                    reject = reject_col.form_submit_button("Reject", use_container_width=True)
                if approve or reject:
                    if not reviewer.strip():
                        st.error("Enter the staff reviewer name first.")
                    else:
                        try:
                            result = requests.post(
                                f"{API}/requests/{item['id']}/decision",
                                json={"approved": bool(approve), "reviewer": reviewer.strip(), "notes": notes.strip()},
                                timeout=20,
                            )
                            result.raise_for_status()
                            st.success(result.json().get("detail", "Decision recorded."))
                            st.rerun()
                        except requests.RequestException as exc:
                            st.error(f"Could not save the review: {exc}")
