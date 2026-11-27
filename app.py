"""LinkGenius AI – Every Link Has a Story. Let AI Explain It."""
from __future__ import annotations

import re
import uuid

import streamlit as st

from modules import ai_analyzer as ai
from modules import database, export_handler
from modules import ui_components as ui
from modules import get_secret
from modules.ai_analyzer import AIConfig, AIError
from modules.content_extractor import extract_content
from modules.url_validator import URLValidationError

st.set_page_config(page_title="LinkGenius AI", page_icon="🔗", layout="wide", initial_sidebar_state="collapsed")

PAGES = ["Home", "Features", "History", "About", "Settings"]
LANGUAGES = ["Urdu", "Hindi", "Arabic", "Persian (Farsi)", "Bengali", "Turkish", "Spanish", "French", "German",
             "Portuguese", "Russian", "Chinese (Simplified)", "Japanese", "Indonesian", "English"]
RTL_LANGUAGES = {"Urdu", "Arabic", "Persian (Farsi)"}
EXAMPLES = {
    "▶️ YouTube": "https://www.youtube.com/watch?v=aircAruvnKk",
    "🌐 Websites": "https://www.python.org/about/",
    "📰 Articles": "https://en.wikipedia.org/wiki/Artificial_intelligence",
    "📄 PDFs": "https://arxiv.org/pdf/1706.03762",
    "🐙 GitHub": "https://github.com/streamlit/streamlit",
    "📝 Google Docs": None,
}
SUGGESTED_QUESTIONS = [
    "What is this link about?", "Explain the main purpose.", "What are the most important points?",
    "Explain this in simple English.", "What can I learn from this resource?", "Give me a detailed explanation.",
]


# --------------------------------------------------------------------------- state
@st.cache_resource
def _init_db() -> bool:
    database.init_db()
    return True


def init_state() -> None:
    try:
        max_chars = int(get_secret("MAX_CONTEXT_CHARS", ai.DEFAULT_MAX_CONTEXT_CHARS))
    except ValueError:
        max_chars = ai.DEFAULT_MAX_CONTEXT_CHARS
    defaults = {
        "dark_mode": False, "nav_page": "Home", "current_id": None, "url_input": "",
        "model": get_secret("GROQ_MODEL", ai.DEFAULT_MODEL), "max_chars": max_chars,
        "default_language": "Urdu", "model_options": [], "compare_result": None,
    }
    for k, v in defaults.items():
        st.session_state.setdefault(k, v)


def get_owner() -> str:
    """Anonymous owner id kept in the page URL (?u=...) so each visitor only sees their own history."""
    if "owner" not in st.session_state:
        value = st.query_params.get("u", "")
        if not re.fullmatch(r"[a-f0-9]{32}", value or ""):
            value = uuid.uuid4().hex
            st.query_params["u"] = value
        st.session_state["owner"] = value
    return st.session_state["owner"]


def get_cfg() -> AIConfig:
    return AIConfig(model=(st.session_state.model or ai.DEFAULT_MODEL).strip(),
                    max_chars=int(st.session_state.max_chars))


# --------------------------------------------------------------------------- callbacks
def clear_input() -> None:
    st.session_state.url_input = ""


def new_analysis() -> None:
    st.session_state.current_id = None
    st.session_state.url_input = ""


def open_analysis(rid: int) -> None:
    st.session_state.current_id = rid
    st.session_state.nav_page = "Home"


def on_example() -> None:
    pick = st.session_state.get("example_pick")
    if pick:
        url = EXAMPLES.get(pick)
        if url:
            st.session_state.url_input = url
            st.session_state.flash = ("info", "Example loaded. Press Analyze Link (or Enter).")
        else:
            st.session_state.flash = ("info", "Paste a public Google Docs link shared as “Anyone with the link can view”.")
        st.session_state.example_pick = None


# --------------------------------------------------------------------------- layout
def render_nav() -> None:
    with st.container(key="topnav"):
        c1, c2, c3 = st.columns([1.6, 4.4, 1.2], vertical_alignment="center")
        c1.markdown(ui.logo_html(), unsafe_allow_html=True)
        c2.radio("Navigation", PAGES, key="nav_page", horizontal=True, label_visibility="collapsed")
        c3.toggle("🌙 Dark", key="dark_mode")


def run_analysis(raw: str, owner: str) -> None:
    limit = int(get_secret("RATE_LIMIT_PER_HOUR", 30) or 30)
    if database.count_recent(owner, 3600) >= limit:
        ui.callout("warn", f"You have reached the limit of {limit} analyses per hour. Please try again later.")
        return
    box = st.container()
    prog = box.progress(0.0)
    msg = box.empty()

    def cb(frac: float, text: str) -> None:
        prog.progress(min(max(frac, 0.0), 1.0))
        msg.markdown(ui.loading_html(text), unsafe_allow_html=True)

    try:
        content = extract_content(raw, cb)
    except URLValidationError as exc:
        box.empty()
        ui.callout("error", str(exc))
        return
    cfg = get_cfg()
    if content["status"] == "none":
        analysis = ai.local_analysis(content)
    else:
        cb(0.75, "AI is reading and analyzing the content…")
        try:
            analysis = ai.analyze(content, cfg)
        except AIError as exc:
            box.empty()
            ui.callout("error", str(exc))
            ui.callout("info", "The link's content was retrieved, but the AI step failed. Check Settings → Test AI connection, then try again.")
            return
    cb(0.95, "Saving your results…")
    st.session_state.current_id = database.save_analysis(owner, content, analysis, cfg.model if analysis.get("ai_used") else "")
    box.empty()
    st.toast("Analysis complete ✅" if content["status"] != "none" else "Link checked – content not accessible")


# --------------------------------------------------------------------------- results
def render_results(record: dict, owner: str) -> None:
    dark = st.session_state.dark_mode
    rid = record["id"]
    c, a = record["content"], record["analysis"]
    tools = [dict(t, label=ai.TOOLS.get(t["tool"], {}).get("label", t["tool"])) for t in database.get_tool_outputs(owner, rid)]
    chat = database.get_chat(owner, rid)
    export_rec = dict(record, tools=tools, chat=chat)

    ui.link_header(record)
    if c["status"] == "none":
        ui.callout("error", "This link could not be analyzed because no readable content was retrieved. Nothing was guessed or invented.")
    elif c["status"] == "partial":
        ui.callout("warn", "Only partial content was available, so this analysis is limited. See “Content limitations”.")

    with st.container(key="actions"):
        cols = st.columns(6)
        cols[0].link_button("🔗 Open link", c["url"], use_container_width=True)
        with cols[1]:
            ui.copy_button(export_handler.build_text(export_rec), "📋 Copy results", dark)
        cols[2].download_button("⬇️ TXT", export_handler.build_text(export_rec), file_name=f"linkgenius-{rid}.txt",
                                mime="text/plain", use_container_width=True, key=f"dl_txt_{rid}")
        cols[3].download_button("⬇️ Markdown", export_handler.build_markdown(export_rec), file_name=f"linkgenius-{rid}.md",
                                mime="text/markdown", use_container_width=True, key=f"dl_md_{rid}")
        try:
            pdf = export_handler.build_pdf(export_rec)
            cols[4].download_button("⬇️ PDF", pdf, file_name=f"linkgenius-{rid}.pdf", mime="application/pdf",
                                    use_container_width=True, key=f"dl_pdf_{rid}")
        except Exception:
            cols[4].button("PDF unavailable", disabled=True, use_container_width=True, key=f"pdf_off_{rid}")
        cols[5].button("➕ Analyze another", on_click=new_analysis, use_container_width=True, key=f"new_{rid}")

    t_an, t_tools, t_chat, t_raw = st.tabs(["📊 Analysis", "🛠️ AI Tools", "💬 Chat", "📄 Extracted content"])
    with t_an:
        render_analysis(record)
    with t_tools:
        render_tools(record, owner, tools)
    with t_chat:
        render_chat(record, owner, chat)
    with t_raw:
        render_raw(c)


def render_analysis(record: dict) -> None:
    c, a = record["content"], record["analysis"]
    with st.expander("🔗 Link information", expanded=True):
        items = [("Original URL", c.get("url")), ("Final URL", c.get("final_url") if c.get("final_url") != c.get("url") else ""),
                 ("Website name", c.get("site_name")), ("Page title", c.get("title")),
                 ("Content category", a.get("content_category") or c.get("category")),
                 ("Accessibility status", export_handler.STATUS_LABELS.get(c.get("status"), "")),
                 ("Analyzed on", ui.fmt_dt(record.get("created_at"))),
                 ("AI model", a.get("model") if a.get("ai_used") else "No AI analysis was possible")]
        items += list((c.get("metadata") or {}).items())
        ui.kv_grid(items)
    with st.expander("❓ What is this link?", expanded=True):
        st.markdown(a.get("what_is_it") or "_Not available._")
    with st.expander("🎯 What is it used for?", expanded=True):
        st.markdown(a.get("used_for") or "_Not available._")
    with st.expander("📖 Detailed explanation", expanded=True):
        st.markdown(a.get("detailed_explanation") or "_Not available._")
    with st.expander("💡 Important information", expanded=True):
        ui.info_cards(a.get("important_information", []))
    with st.expander("📌 Key points", expanded=True):
        if a.get("key_points"):
            st.markdown("\n".join(f"- {p}" for p in a["key_points"]))
        else:
            st.caption("No key points available.")
    with st.expander("👥 Who should use it?", expanded=True):
        st.markdown(a.get("who_should_use") or "_Not available._")
    with st.expander("📝 Summary", expanded=True):
        st.markdown(a.get("summary") or "_Not available._")
    with st.expander("⚠️ Content limitations", expanded=bool(a.get("limitations"))):
        if a.get("limitations"):
            st.markdown("\n".join(f"- {x}" for x in a["limitations"]))
        else:
            st.markdown("No limitations were reported. The analysis is based only on the retrieved content.")


def render_raw(c: dict) -> None:
    st.caption("This is exactly what LinkGenius AI retrieved and sent to the AI – nothing more.")
    if c.get("headings"):
        with st.expander(f"Headings found ({len(c['headings'])})"):
            st.markdown("\n".join(f"- {h}" for h in c["headings"]))
    if c.get("description"):
        st.markdown(f"**Description:** {c['description']}")
    text = c.get("text", "")
    if text:
        st.caption(f"{len(text):,} characters of text retrieved. Showing the first 6,000.")
        st.text(text[:6000])
    else:
        st.info("No main text was retrieved.")


def render_tools(record: dict, owner: str, saved: list[dict]) -> None:
    rid, c, a = record["id"], record["content"], record["analysis"]
    if c["status"] == "none":
        ui.callout("info", "AI tools need readable content, and none was retrieved for this link.")
        return
    cfg = get_cfg()
    lang = st.selectbox("Language for “Translate Results”", LANGUAGES,
                        index=LANGUAGES.index(st.session_state.default_language), key=f"lang_{rid}")
    just = None
    cols = st.columns(2)
    for i, (key, spec) in enumerate(ai.TOOLS.items()):
        if cols[i % 2].button(f"{spec['icon']} {spec['label']}", key=f"tool_{key}_{rid}", use_container_width=True):
            with st.spinner(f"Running “{spec['label']}”…"):
                try:
                    out = ai.run_tool(c, a, key, cfg, language=lang)
                    database.save_tool_output(owner, rid, key, lang if key == "translate" else "", out)
                    just = (key, lang if key == "translate" else "")
                except AIError as exc:
                    ui.callout("error", str(exc))
    saved = [dict(t, label=ai.TOOLS.get(t["tool"], {}).get("label", t["tool"])) for t in database.get_tool_outputs(owner, rid)]
    if not saved:
        st.caption("Pick a tool above – results appear here and are saved with this analysis.")
        return
    st.markdown("#### Results")
    for t in reversed(saved):
        title = f"{ai.TOOLS.get(t['tool'], {}).get('icon', '')} {t['label']}" + (f" – {t['language']}" if t["language"] else "")
        with st.expander(title, expanded=(just == (t["tool"], t["language"]))):
            ui.markdown_dir(t["output"], t["language"] in RTL_LANGUAGES)
            ui.copy_button(t["output"], "📋 Copy", st.session_state.dark_mode)


def render_chat(record: dict, owner: str, chat: list[dict]) -> None:
    rid, c, a = record["id"], record["content"], record["analysis"]
    if c["status"] == "none":
        ui.callout("info", "Chat needs readable content, and none was retrieved for this link.")
        return
    st.caption("Answers come from the analyzed content. If something isn't covered, the AI will say so.")
    if not chat:
        cols = st.columns(2)
        for i, q in enumerate(SUGGESTED_QUESTIONS):
            if cols[i % 2].button(q, key=f"sq_{rid}_{i}", use_container_width=True):
                st.session_state.pending_q = q
    for m in chat:
        with st.chat_message(m["role"]):
            st.markdown(m["content"])
    question = st.chat_input("Ask anything about this link…", key=f"chat_{rid}") or st.session_state.pop("pending_q", None)
    if question:
        with st.chat_message("user"):
            st.markdown(question)
        with st.chat_message("assistant"):
            with st.spinner("Thinking…"):
                try:
                    answer = ai.chat(c, a, chat, question, get_cfg())
                except AIError as exc:
                    answer = None
                    ui.callout("error", str(exc))
            if answer:
                st.markdown(answer)
                database.add_chat(owner, rid, "user", question)
                database.add_chat(owner, rid, "assistant", answer)
    if chat:
        def _clear(): database.clear_chat(owner, rid)
        st.button("🗑️ Clear chat", on_click=_clear, key=f"clr_{rid}")


# --------------------------------------------------------------------------- pages
def page_home(owner: str) -> None:
    ui.hero()
    with st.container(key="searchcard"):
        with st.form("analyze_form", border=False):
            st.text_input("Link", key="url_input", label_visibility="collapsed",
                          placeholder="Paste your link here to discover what it's about...")
            c1, c2, _ = st.columns([1.4, 1, 3])
            submitted = c1.form_submit_button("✨ Analyze Link", type="primary", use_container_width=True)
            c2.form_submit_button("Clear", on_click=clear_input, use_container_width=True)
        p1, p2 = st.columns([1.4, 3.6], vertical_alignment="center")
        with p1:
            ui.paste_button(st.session_state.dark_mode)
        p2.markdown('<div class="hint" style="text-align:left">Press <b>Enter</b> to analyze · public links only</div>', unsafe_allow_html=True)
    st.pills("Try an example", list(EXAMPLES.keys()), selection_mode="single", key="example_pick",
             on_change=on_example, label_visibility="collapsed")
    flash = st.session_state.pop("flash", None)
    if flash:
        ui.callout(flash[0], flash[1])
    if submitted:
        run_analysis(st.session_state.url_input, owner)
    rid = st.session_state.current_id
    record = database.get_analysis(owner, rid) if rid else None
    if record:
        render_results(record, owner)
    else:
        st.session_state.current_id = None
        ui.how_it_works()
        ui.supported_grid()


def page_features() -> None:
    st.markdown('<div class="section-title" style="margin-top:.5rem">Everything you need to understand a link</div>', unsafe_allow_html=True)
    ui.cards_html([(s["icon"], s["label"], d) for (k, s), d in zip(ai.TOOLS.items(), [
        "A 3–4 sentence overview you can read in seconds.", "A structured summary of every major part.",
        "Short sentences and common words for easy reading.", "Zero background needed – terms are explained.",
        "The most important points, ranked.", "Names, dates, numbers and steps stated in the content.",
        "Overview, key concepts, details and review questions.", "The main topics with one line each.",
        "Translate the whole analysis (Urdu, Arabic and right-to-left languages supported).",
        "Questions and answers based on the content."])])
    ui.cards_html([
        ("💬", "Chat about the link", "Ask follow-up questions. Answers stay grounded in the extracted content."),
        ("🕘", "History & saved results", "Every analysis is saved. Reopen, export or delete it anytime."),
        ("⚖️", "Compare two links", "See similarities, differences, purposes and key facts side by side."),
        ("📤", "Export", "Copy the results, or download them as TXT, Markdown or PDF."),
        ("🛡️", "Secure fetching", "Blocks localhost/private networks, re-checks redirects, limits size and time."),
        ("🌗", "Dark & light mode", "A clean, responsive design for desktop, tablet and mobile."),
    ])


def page_history(owner: str) -> None:
    st.markdown('<div class="section-title" style="margin-top:.5rem">Your analyses</div>', unsafe_allow_html=True)
    search = st.text_input("Search history", placeholder="Search by title, website or link…", label_visibility="collapsed")
    rows = database.list_analyses(owner, search)
    if not rows:
        ui.empty_state("🕘", "No saved analyses yet" if not search else "No matches",
                       "Analyze a link on the Home page and it will appear here." if not search else "Try a different search.")
        return
    if len(rows) >= 2:
        with st.expander("⚖️ Compare two analyses"):
            labels = {r["id"]: f"{(r['title'] or r['url'])[:70]} – {r['site_name']}" for r in rows}
            ids = list(labels)
            a_id = st.selectbox("First link", ids, format_func=labels.get, key="cmp_a")
            b_id = st.selectbox("Second link", ids, index=1, format_func=labels.get, key="cmp_b")
            if st.button("Compare", type="primary", key="cmp_go"):
                if a_id == b_id:
                    ui.callout("warn", "Please choose two different analyses.")
                else:
                    ra, rb = database.get_analysis(owner, a_id), database.get_analysis(owner, b_id)
                    if ra["content"]["status"] == "none" or rb["content"]["status"] == "none":
                        ui.callout("warn", "One of these links had no readable content, so it can't be compared.")
                    else:
                        with st.spinner("Comparing…"):
                            try:
                                st.session_state.compare_result = ai.compare(ra, rb, get_cfg())
                            except AIError as exc:
                                ui.callout("error", str(exc))
            if st.session_state.compare_result:
                st.markdown(st.session_state.compare_result)
    for r in rows:
        with st.container(key=f"row_{r['id']}"):
            c1, c2, c3 = st.columns([6, 1.2, 1.2], vertical_alignment="center")
            c1.markdown(ui._h(f'<div style="font-weight:700;color:var(--text)">{ui.esc(r["title"] or r["url"])}</div>'
                              f'<div style="color:var(--muted);font-size:.82rem;word-break:break-all">{ui.esc(r["url"])}</div>'
                              f'<div style="margin-top:.35rem">{ui.status_badge(r["status"])}<span class="badge info">{ui.esc(r["category"] or "")}</span>'
                              f'<span style="color:var(--muted);font-size:.78rem">{ui.esc(ui.fmt_dt(r["created_at"]))}</span></div>'),
                        unsafe_allow_html=True)
            c2.button("Open", key=f"open_{r['id']}", on_click=open_analysis, args=(r["id"],), use_container_width=True)
            def _del(rid=r["id"]):
                database.delete_analysis(owner, rid)
                if st.session_state.current_id == rid:
                    st.session_state.current_id = None
            c3.button("Delete", key=f"del_{r['id']}", on_click=_del, use_container_width=True)
    st.divider()
    sure = st.checkbox("I understand that deleting all history cannot be undone", key="confirm_wipe")
    if st.button("🗑️ Delete all history", disabled=not sure):
        database.delete_all(owner)
        st.session_state.current_id = None
        st.toast("History deleted")
        st.rerun()


def page_about() -> None:
    st.markdown('<div class="section-title" style="margin-top:.5rem">About LinkGenius AI</div><div class="section-sub">Every Link Has a Story. Let AI Explain It.</div>', unsafe_allow_html=True)
    ui.how_it_works()
    ui.cards_html([
        ("🛡️", "Security", "Only http/https, no private networks, every redirect re-validated, time and size limits, nothing is executed."),
        ("🔐", "Privacy", "Your history is tied to the private ?u=… code in your address bar. Anyone with that URL can see it, so don't share it."),
        ("🧾", "Honest by design", "If content can't be retrieved, LinkGenius AI says so instead of guessing."),
        ("⚠️", "Limits", "Login-only pages, JavaScript-only pages, private files and scanned PDFs (no OCR) can't be fully read."),
    ])


def page_settings(owner: str) -> None:
    st.markdown('<div class="section-title" style="margin-top:.5rem">Settings</div>', unsafe_allow_html=True)
    has_key = bool(ai.get_api_key())
    ui.callout("success" if has_key else "error",
               "Groq API key detected (hidden for security)." if has_key else
               "No Groq API key found. Add GROQ_API_KEY to Streamlit secrets or environment variables.")
    st.session_state.model = st.text_input("Groq model ID", value=st.session_state.model,
                                           help="Any chat model available on your Groq account.")
    c1, c2 = st.columns([1, 2], vertical_alignment="bottom")
    if c1.button("Load models from Groq"):
        try:
            st.session_state.model_options = ai.list_models()
        except AIError as exc:
            ui.callout("error", str(exc))
    if st.session_state.model_options:
        pick = c2.selectbox("Available models", st.session_state.model_options,
                            index=st.session_state.model_options.index(st.session_state.model)
                            if st.session_state.model in st.session_state.model_options else 0)
        if pick != st.session_state.model:
            st.session_state.model = pick
            st.rerun()
    st.session_state.max_chars = st.slider("Max content sent to AI (characters)", 4000, 60000,
                                           int(st.session_state.max_chars), step=1000,
                                           help="Lower this if you hit Groq rate/size limits.")
    st.session_state.default_language = st.selectbox("Default translation language", LANGUAGES,
                                                     index=LANGUAGES.index(st.session_state.default_language))
    if st.button("🔌 Test AI connection"):
        with st.spinner("Contacting Groq…"):
            try:
                reply = ai.test_connection(get_cfg())
                ui.callout("success", f"Connected. Model replied: {reply[:40]}")
            except AIError as exc:
                ui.callout("error", str(exc))
    st.caption("Settings last for this browser session. Set GROQ_MODEL / MAX_CONTEXT_CHARS in secrets to change the defaults.")


def main() -> None:
    init_state()
    _init_db()
    owner = get_owner()
    ui.inject_css(st.session_state.dark_mode)
    render_nav()
    page = st.session_state.nav_page
    if page == "Home":
        page_home(owner)
    elif page == "Features":
        page_features()
    elif page == "History":
        page_history(owner)
    elif page == "About":
        page_about()
    else:
        page_settings(owner)


main()
