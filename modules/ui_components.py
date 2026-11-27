"""Design system and reusable UI pieces (CSS theme, cards, badges, copy/paste helpers)."""
from __future__ import annotations

import html
import json
import re

import streamlit as st
import streamlit.components.v1 as components

esc = html.escape

LIGHT = {
    "bg": "#f6f7fb", "surface": "#ffffff", "surface2": "#eef0f8", "text": "#0f172a", "muted": "#5b6478",
    "border": "#e4e7f0", "accent": "#6366f1", "accent2": "#8b5cf6", "accent3": "#06b6d4",
    "accentSoft": "rgba(99,102,241,.12)", "glow1": "rgba(99,102,241,.16)", "glow2": "rgba(6,182,212,.14)",
    "shadow": "0 10px 30px rgba(15,23,42,.07)", "navbg": "rgba(255,255,255,.8)",
}
DARK = {
    "bg": "#0a0c12", "surface": "#12151f", "surface2": "#1a1e2b", "text": "#e9ebf5", "muted": "#9aa3ba",
    "border": "#252a3a", "accent": "#818cf8", "accent2": "#a78bfa", "accent3": "#22d3ee",
    "accentSoft": "rgba(129,140,248,.16)", "glow1": "rgba(99,102,241,.22)", "glow2": "rgba(34,211,238,.12)",
    "shadow": "0 10px 30px rgba(0,0,0,.45)", "navbg": "rgba(18,21,31,.8)",
}

STATIC_CSS = """
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700;800&display=swap');
html, body, .stApp, button, input, textarea, select { font-family: 'Inter', -apple-system, 'Segoe UI', Roboto, sans-serif; }
.stApp { background: radial-gradient(900px 420px at 12% -8%, var(--glow1), transparent 60%), radial-gradient(800px 400px at 92% 0%, var(--glow2), transparent 60%), var(--bg); background-attachment: fixed; }
header[data-testid="stHeader"] { background: transparent; height: 0; }
[data-testid="stToolbar"], [data-testid="stDecoration"], #MainMenu, footer, [data-testid="stSidebar"], [data-testid="stSidebarCollapsedControl"], [data-testid="collapsedControl"] { display: none !important; }
.block-container { max-width: 1080px; padding: 1.2rem 1.4rem 4rem; }
.stApp h1, .stApp h2, .stApp h3, .stApp h4, .stApp h5, .stApp h6, .stApp p, .stApp li, .stApp label, .stApp [data-testid="stMarkdownContainer"] { color: var(--text); }
.stApp [data-testid="stCaptionContainer"], .stApp [data-testid="stCaptionContainer"] p { color: var(--muted); }
.stApp a { color: var(--accent); }
.st-key-topnav { background: var(--navbg); backdrop-filter: blur(14px); border: 1px solid var(--border); border-radius: 18px; padding: .45rem 1rem; margin-bottom: 1.6rem; box-shadow: var(--shadow); }
.st-key-topnav div[role="radiogroup"] { gap: .2rem; flex-wrap: wrap; justify-content: center; }
.st-key-topnav div[role="radiogroup"] label { padding: .38rem .9rem; border-radius: 999px; cursor: pointer; margin: 0; transition: background .2s; }
.st-key-topnav div[role="radiogroup"] label > div:first-child { display: none; }
.st-key-topnav div[role="radiogroup"] label p { color: var(--muted); font-weight: 500; font-size: .92rem; margin: 0; }
.st-key-topnav div[role="radiogroup"] label:hover { background: var(--surface2); }
.st-key-topnav div[role="radiogroup"] label:has(input:checked) { background: var(--accentSoft); }
.st-key-topnav div[role="radiogroup"] label:has(input:checked) p { color: var(--accent); font-weight: 700; }
.logo { display: flex; align-items: center; gap: .55rem; font-weight: 800; font-size: 1.12rem; color: var(--text); letter-spacing: -.02em; }
.logo-mark { width: 32px; height: 32px; border-radius: 10px; display: grid; place-items: center; color: #fff; font-size: 1rem; background: linear-gradient(135deg, var(--accent), var(--accent2) 55%, var(--accent3)); box-shadow: 0 6px 16px rgba(99,102,241,.35); }
.hero { text-align: center; padding: 1.8rem 0 1.4rem; }
.eyebrow { display: inline-block; padding: .3rem .8rem; border-radius: 999px; background: var(--accentSoft); color: var(--accent); font-weight: 600; font-size: .82rem; margin-bottom: 1rem; }
.hero h1 { font-size: 3.4rem; line-height: 1.08; font-weight: 800; letter-spacing: -.035em; margin: 0 0 .9rem; padding: 0; color: var(--text); }
.grad { background: linear-gradient(90deg, var(--accent), var(--accent2), var(--accent3)); -webkit-background-clip: text; background-clip: text; -webkit-text-fill-color: transparent; }
.hero .sub { color: var(--muted); font-size: 1.15rem; max-width: 640px; margin: 0 auto; line-height: 1.6; }
.tagline { color: var(--muted); font-size: .85rem; margin-top: .8rem; }
.st-key-searchcard { background: var(--surface); border: 1px solid var(--border); border-radius: 24px; padding: 1.1rem 1.2rem .6rem; box-shadow: var(--shadow); }
.stApp [data-testid="stForm"] { border: none; padding: 0; background: transparent; }
.stApp .stTextInput [data-baseweb="input"], .stApp .stTextArea [data-baseweb="textarea"], .stApp .stNumberInput [data-baseweb="input"] { background: var(--surface); border: 1.5px solid var(--border); border-radius: 16px; transition: border-color .2s, box-shadow .2s; }
.stApp .stTextInput [data-baseweb="base-input"], .stApp .stTextArea textarea, .stApp .stNumberInput [data-baseweb="base-input"] { background: transparent; }
.stApp .stTextInput [data-baseweb="input"]:focus-within { border-color: var(--accent); box-shadow: 0 0 0 4px var(--accentSoft); }
.stApp .stTextInput input, .stApp .stTextArea textarea, .stApp .stNumberInput input { color: var(--text); font-size: 1.02rem; padding: .95rem 1.1rem; -webkit-text-fill-color: var(--text); }
.stApp input::placeholder, .stApp textarea::placeholder { color: var(--muted); -webkit-text-fill-color: var(--muted); opacity: .85; }
.stApp [data-baseweb="select"] > div { background: var(--surface); border: 1.5px solid var(--border); border-radius: 14px; color: var(--text); }
.stApp [data-baseweb="select"] * { color: var(--text); }
div[data-baseweb="popover"] ul, div[data-baseweb="popover"] [role="listbox"], div[data-baseweb="popover"] > div { background: var(--surface) !important; color: var(--text); }
div[data-baseweb="popover"] li, div[data-baseweb="popover"] [role="option"] { color: var(--text) !important; background: var(--surface) !important; }
div[data-baseweb="popover"] li:hover, div[data-baseweb="popover"] [role="option"]:hover { background: var(--surface2) !important; }
.stApp [data-testid="stBaseButton-secondary"], .stApp [data-testid="stBaseButton-secondaryFormSubmit"], .stApp [data-testid^="stBaseLinkButton"], .stApp [data-testid="stDownloadButton"] button { background: var(--surface); color: var(--text); border: 1px solid var(--border); border-radius: 12px; font-weight: 600; padding: .5rem 1rem; transition: all .2s; }
.stApp [data-testid="stBaseButton-secondary"]:hover, .stApp [data-testid="stBaseButton-secondaryFormSubmit"]:hover, .stApp [data-testid^="stBaseLinkButton"]:hover, .stApp [data-testid="stDownloadButton"] button:hover { border-color: var(--accent); color: var(--accent); transform: translateY(-1px); }
.stApp [data-testid="stBaseButton-primary"], .stApp [data-testid="stBaseButton-primaryFormSubmit"] { background: linear-gradient(135deg, var(--accent), var(--accent2)); border: none; border-radius: 12px; font-weight: 700; padding: .6rem 1.2rem; box-shadow: 0 8px 20px rgba(99,102,241,.35); transition: all .2s; }
.stApp [data-testid="stBaseButton-primary"]:hover, .stApp [data-testid="stBaseButton-primaryFormSubmit"]:hover { transform: translateY(-1px); box-shadow: 0 12px 26px rgba(99,102,241,.45); }
.stApp [data-testid="stBaseButton-primary"] p, .stApp [data-testid="stBaseButton-primaryFormSubmit"] p { color: #fff; }
.stApp button p, .stApp [data-testid^="stBaseLinkButton"] p { color: inherit; }
.stApp [data-testid="stBaseButton-pills"] { background: var(--surface); border: 1px solid var(--border); color: var(--text); border-radius: 999px; }
.stApp [data-testid="stBaseButton-pillsActive"] { background: var(--accentSoft); border: 1px solid var(--accent); color: var(--accent); border-radius: 999px; }
.stApp button:focus-visible, .stApp input:focus-visible, .stApp a:focus-visible { outline: 3px solid var(--accent); outline-offset: 2px; }
.stApp [data-testid="stExpander"] { border: 1px solid var(--border); border-radius: 16px; background: var(--surface); overflow: hidden; margin-bottom: .6rem; }
.stApp [data-testid="stExpander"] summary { padding: .7rem 1rem; }
.stApp [data-testid="stExpander"] summary p { font-weight: 700; }
.stApp [data-testid="stExpander"] summary:hover { background: var(--surface2); }
.stApp .stTabs [data-baseweb="tab-list"] { gap: .3rem; border-bottom: 1px solid var(--border); }
.stApp .stTabs [data-baseweb="tab"] { color: var(--muted); font-weight: 600; background: transparent; }
.stApp .stTabs [aria-selected="true"] { color: var(--accent); }
.stApp .stTabs [data-baseweb="tab-highlight"] { background-color: var(--accent); }
.stApp .stTabs [data-baseweb="tab-border"] { background-color: transparent; }
.stApp [data-testid="stChatMessage"] { background: var(--surface); border: 1px solid var(--border); border-radius: 16px; padding: .8rem 1rem; }
.stApp [data-testid="stChatInput"] { background: var(--surface); border: 1.5px solid var(--border); border-radius: 16px; }
.stApp [data-testid="stChatInput"] textarea { color: var(--text); background: transparent; -webkit-text-fill-color: var(--text); }
.stApp [data-testid="stAlert"] { background: var(--surface); border: 1px solid var(--border); border-radius: 14px; }
.stApp [data-testid="stAlert"] * { color: var(--text); }
.stApp [data-testid="stCode"] pre, .stApp pre { background: var(--surface2); color: var(--text); border-radius: 12px; }
.stApp code { color: var(--accent); background: var(--surface2); }
.stApp [data-testid="stProgress"] > div > div > div { background: linear-gradient(90deg, var(--accent), var(--accent3)); }
[class*="st-key-row_"] { background: var(--surface); border: 1px solid var(--border); border-radius: 18px; padding: .8rem 1rem; margin-bottom: .7rem; }
.lg-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(220px, 1fr)); gap: 1rem; margin: 1rem 0; }
.lg-card { background: var(--surface); border: 1px solid var(--border); border-radius: 20px; padding: 1.15rem 1.25rem; box-shadow: var(--shadow); transition: transform .2s, border-color .2s; }
.lg-card:hover { transform: translateY(-2px); border-color: var(--accent); }
.lg-card .ic { font-size: 1.5rem; margin-bottom: .45rem; }
.lg-card .t { font-weight: 700; color: var(--text); margin-bottom: .25rem; }
.lg-card .d { color: var(--muted); font-size: .92rem; line-height: 1.55; }
.step-n { display: inline-grid; place-items: center; width: 30px; height: 30px; border-radius: 50%; background: linear-gradient(135deg, var(--accent), var(--accent2)); color: #fff; font-weight: 700; margin-bottom: .6rem; }
.section-title { font-size: 1.5rem; font-weight: 800; letter-spacing: -.02em; color: var(--text); margin: 2.2rem 0 .3rem; text-align: center; }
.section-sub { color: var(--muted); text-align: center; margin-bottom: .6rem; }
.link-head { display: flex; gap: 1rem; align-items: center; background: var(--surface); border: 1px solid var(--border); border-radius: 22px; padding: 1.1rem 1.3rem; box-shadow: var(--shadow); margin: 1.4rem 0 .9rem; }
.link-head img { width: 44px; height: 44px; border-radius: 12px; background: var(--surface2); padding: 6px; flex: none; }
.link-head .ttl { font-weight: 800; font-size: 1.2rem; color: var(--text); line-height: 1.3; word-break: break-word; }
.link-head .url { color: var(--muted); font-size: .85rem; word-break: break-all; margin: .15rem 0 .45rem; }
.badge { display: inline-block; padding: .18rem .65rem; border-radius: 999px; font-size: .76rem; font-weight: 700; margin: 0 .35rem .25rem 0; }
.badge.ok { background: rgba(16,185,129,.14); color: #10b981; }
.badge.warn { background: rgba(245,158,11,.16); color: #d97706; }
.badge.bad { background: rgba(239,68,68,.14); color: #ef4444; }
.badge.info { background: var(--accentSoft); color: var(--accent); }
.kv-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(230px, 1fr)); gap: .7rem; }
.kv { background: var(--surface2); border-radius: 14px; padding: .7rem .9rem; }
.kv .k { color: var(--muted); font-size: .74rem; font-weight: 700; text-transform: uppercase; letter-spacing: .05em; }
.kv .v { color: var(--text); font-size: .93rem; margin-top: .15rem; word-break: break-word; }
.callout { border-radius: 14px; padding: .8rem 1rem; margin: .6rem 0; border: 1px solid var(--border); border-left-width: 5px; background: var(--surface); color: var(--text); line-height: 1.55; }
.callout.error { border-left-color: #ef4444; } .callout.warn { border-left-color: #f59e0b; } .callout.info { border-left-color: var(--accent); } .callout.success { border-left-color: #10b981; }
.empty { text-align: center; padding: 2.5rem 1rem; color: var(--muted); border: 1.5px dashed var(--border); border-radius: 22px; background: var(--surface); }
.empty .big { font-size: 2.4rem; } .empty .h { font-weight: 700; color: var(--text); margin: .4rem 0 .2rem; font-size: 1.1rem; }
.loading { display: flex; align-items: center; gap: .8rem; color: var(--text); font-weight: 600; padding: .3rem 0 .6rem; }
.spinner { width: 20px; height: 20px; border-radius: 50%; border: 3px solid var(--accentSoft); border-top-color: var(--accent); animation: lgspin .8s linear infinite; }
@keyframes lgspin { to { transform: rotate(360deg); } }
.hint { color: var(--muted); font-size: .82rem; text-align: center; margin: .2rem 0 .6rem; }
@media (max-width: 768px) {
  .block-container { padding: 1rem .8rem 3rem; }
  .hero h1 { font-size: 2.2rem; } .hero .sub { font-size: 1rem; }
  .link-head { flex-direction: column; align-items: flex-start; }
}
"""


def inject_css(dark: bool) -> None:
    theme = DARK if dark else LIGHT
    root = ":root{" + "".join(f"--{k}:{v};" for k, v in theme.items()) + "color-scheme:" + ("dark" if dark else "light") + ";}"
    css = "".join(line.strip() + " " for line in (root + STATIC_CSS).splitlines())
    st.markdown(f"<style>{css}</style>", unsafe_allow_html=True)


def _h(s: str) -> str:
    return "".join(line.strip() for line in s.strip().splitlines())


def logo_html() -> str:
    return _h('<div class="logo"><div class="logo-mark">🔗</div><span>LinkGenius <span class="grad">AI</span></span></div>')


def hero() -> None:
    st.markdown(_h("""
    <div class="hero">
      <div class="eyebrow">✨ AI-powered link intelligence</div>
      <h1>Understand Any Link <span class="grad">with AI</span></h1>
      <div class="sub">One link. Complete understanding. Discover what is hidden behind every link with intelligent AI analysis.</div>
      <div class="tagline">Every Link Has a Story. Let AI Explain It.</div>
    </div>"""), unsafe_allow_html=True)


def _cards(items, numbered=False) -> str:
    out = []
    for i, (icon, title, desc) in enumerate(items, 1):
        head = f'<div class="step-n">{i}</div>' if numbered else f'<div class="ic">{icon}</div>'
        out.append(f'<div class="lg-card">{head}<div class="t">{esc(title)}</div><div class="d">{esc(desc)}</div></div>')
    return '<div class="lg-grid">' + "".join(out) + "</div>"


def how_it_works() -> None:
    st.markdown('<div class="section-title">How it works</div><div class="section-sub">Three simple steps. No setup, no menus.</div>', unsafe_allow_html=True)
    st.markdown(_cards([
        ("", "Paste your link", "Drop in any public website, video, PDF, repository or document link."),
        ("", "AI reads the real content", "LinkGenius AI safely retrieves the page, video transcript or document text, then analyzes it."),
        ("", "Get complete understanding", "Read a clear explanation, ask questions, create study notes and export the results."),
    ], numbered=True), unsafe_allow_html=True)


SUPPORTED = [
    ("🌐", "Websites & articles", "Blogs, news, documentation, product pages and educational sites."),
    ("▶️", "YouTube videos", "Title, description and transcript when YouTube provides one."),
    ("📄", "PDF & Word files", "Text is extracted from public PDF and .docx documents."),
    ("🐙", "GitHub", "Public repositories and profiles: README, languages, topics, files."),
    ("📝", "Google Docs & Drive", "Files shared as “Anyone with the link can view”."),
    ("🔒", "Safe by design", "Private networks are blocked and every redirect is re-checked."),
]


def supported_grid() -> None:
    st.markdown('<div class="section-title">What you can analyze</div>', unsafe_allow_html=True)
    st.markdown(_cards(SUPPORTED), unsafe_allow_html=True)


def cards_html(items) -> None:
    st.markdown(_cards(items), unsafe_allow_html=True)


def status_badge(status: str) -> str:
    cls, text = {"full": ("ok", "✓ Fully analyzed"), "partial": ("warn", "◐ Partially analyzed"),
                 "none": ("bad", "✕ Not analyzed")}.get(status, ("info", status))
    return f'<span class="badge {cls}">{text}</span>'


def link_header(record: dict) -> None:
    c, a = record["content"], record["analysis"]
    fav = c.get("favicon") or ""
    img = f'<img src="{esc(fav, quote=True)}" alt="" loading="lazy">' if fav.startswith("https://") else ""
    badges = (status_badge(c.get("status", "")) +
              f'<span class="badge info">{esc(a.get("content_category") or c.get("category", ""))}</span>')
    st.markdown(_h(f'<div class="link-head">{img}<div style="min-width:0"><div class="ttl">{esc(c.get("title") or c.get("site_name") or "Untitled")}</div>'
                   f'<div class="url">{esc(c.get("url", ""))}</div>{badges}</div></div>'), unsafe_allow_html=True)


def kv_grid(items) -> None:
    cells = "".join(f'<div class="kv"><div class="k">{esc(str(k))}</div><div class="v">{esc(str(v))}</div></div>'
                    for k, v in items if v not in (None, ""))
    st.markdown(f'<div class="kv-grid">{cells}</div>', unsafe_allow_html=True)


def info_cards(items) -> None:
    if not items:
        st.caption("No specific facts were identified in the available content.")
        return
    cells = "".join(f'<div class="kv"><div class="k">{esc(i.get("label") or "Detail")}</div><div class="v">{esc(i.get("value", ""))}</div></div>'
                    for i in items)
    st.markdown(f'<div class="kv-grid">{cells}</div>', unsafe_allow_html=True)


def callout(kind: str, text: str) -> None:
    icon = {"error": "⚠️", "warn": "⚠️", "info": "ℹ️", "success": "✅"}.get(kind, "ℹ️")
    st.markdown(f'<div class="callout {kind}">{icon} {esc(text)}</div>', unsafe_allow_html=True)


def empty_state(icon: str, title: str, text: str) -> None:
    st.markdown(f'<div class="empty"><div class="big">{icon}</div><div class="h">{esc(title)}</div><div>{esc(text)}</div></div>', unsafe_allow_html=True)


def loading_html(text: str) -> str:
    return f'<div class="loading"><div class="spinner"></div><div>{esc(text)}</div></div>'


def markdown_dir(text: str, rtl: bool) -> None:
    """Render AI markdown; right-to-left languages (Urdu, Arabic…) are aligned correctly."""
    if rtl:
        safe = html.escape(text, quote=False)
        st.markdown(f'<div dir="rtl" style="text-align:right">\n\n{safe}\n\n</div>', unsafe_allow_html=True)
    else:
        st.markdown(text)


def fmt_dt(iso: str) -> str:
    return (iso or "").replace("T", " ").replace("+00:00", " UTC")


# --------------------------------------------------------------------------- iframe helpers
def _btn_style(dark: bool) -> str:
    bg, fg, border = ("#12151f", "#e9ebf5", "#252a3a") if dark else ("#ffffff", "#0f172a", "#e4e7f0")
    return (f"html,body{{margin:0;padding:0;background:transparent}}"
            f"button{{width:100%;height:40px;border-radius:12px;border:1px solid {border};background:{bg};color:{fg};"
            f"font:600 14px Inter,system-ui,sans-serif;cursor:pointer;transition:all .2s}}"
            f"button:hover{{border-color:#6366f1;color:#6366f1}}")


def copy_button(text: str, label: str, dark: bool, height: int = 44) -> None:
    payload = json.dumps(text).replace("</", "<\\/")
    doc = ("<style>__STYLE__</style><button id='b' type='button'>__LABEL__</button><script>"
           "const text=__PAYLOAD__;const btn=document.getElementById('b');const orig=btn.textContent;"
           "async function copy(){try{await navigator.clipboard.writeText(text);}catch(e){"
           "const ta=document.createElement('textarea');ta.value=text;ta.style.position='fixed';ta.style.opacity='0';"
           "document.body.appendChild(ta);ta.focus();ta.select();try{document.execCommand('copy');}catch(_e){}"
           "document.body.removeChild(ta);}btn.textContent='✅ Copied!';setTimeout(()=>{btn.textContent=orig;},1800);}"
           "btn.addEventListener('click',copy);</script>")
    doc = doc.replace("__STYLE__", _btn_style(dark)).replace("__LABEL__", esc(label)).replace("__PAYLOAD__", payload)
    components.html(doc, height=height)


def paste_button(dark: bool) -> None:
    doc = ("<style>__STYLE__</style><button id='b' type='button'>📋 Paste from clipboard</button><script>"
           "const btn=document.getElementById('b');const orig=btn.textContent;"
           "function flash(m){btn.textContent=m;setTimeout(()=>{btn.textContent=orig;},2200);}"
           "btn.addEventListener('click',async()=>{try{let text=null;"
           "try{text=await window.parent.navigator.clipboard.readText();}catch(e){}"
           "if(text===null){try{text=await navigator.clipboard.readText();}catch(e){}}"
           "if(text===null){flash('Press Ctrl+V in the box');return;}"
           "const doc=window.parent.document;"
           "const input=doc.querySelector('input[placeholder^=\"Paste your link\"]');"
           "if(!input){flash('Press Ctrl+V in the box');return;}"
           "const setter=Object.getOwnPropertyDescriptor(window.parent.HTMLInputElement.prototype,'value').set;"
           "setter.call(input,text.trim());input.dispatchEvent(new Event('input',{bubbles:true}));input.focus();"
           "flash('✅ Pasted – press Enter');}catch(e){flash('Press Ctrl+V in the box');}});</script>")
    components.html(doc.replace("__STYLE__", _btn_style(dark)), height=44)
