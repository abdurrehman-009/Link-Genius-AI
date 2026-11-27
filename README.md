# 🔗 LinkGenius AI

**Every Link Has a Story. Let AI Explain It.**

Paste a public link → click **Analyze Link** → get a complete, content-based explanation.
LinkGenius AI retrieves the real content behind a link (page text, video transcript, PDF text,
GitHub README…), sends it to a Groq model and shows a professional results dashboard.
If content cannot be retrieved, it says so — it never invents anything.

## Features
- Link types: websites, articles, news, docs, product pages, YouTube, PDFs, Word (.docx), GitHub repos/profiles, public Google Docs/Sheets/Slides, public Google Drive files, public social pages (limited).
- Results: link info, what it is, what it is used for, detailed explanation, important info cards, key points, who should use it, summary, content limitations.
- 10 AI tools: quick summary, detailed summary, simple English, beginner explanation, important points, key facts, study notes, main topics, translate (Urdu/Arabic are shown right-to-left), Q&A.
- Chat about each analyzed link (grounded in the extracted content, per-link memory).
- History (SQLite): reopen, search, delete, **compare two analyses**.
- Export: copy, TXT, Markdown, PDF.
- Dark/light mode, responsive layout, loading progress, friendly errors.

## Project structure
```
linkgenius-ai/
├── app.py
├── requirements.txt
├── README.md
├── .gitignore
├── modules/
│   ├── __init__.py          (secrets helper)
│   ├── url_validator.py     (validation, SSRF protection, safe fetching)
│   ├── content_extractor.py (websites, GitHub, Google, PDF, text, social)
│   ├── ai_analyzer.py       (Groq analysis, tools, chat, compare)
│   ├── youtube_handler.py
│   ├── pdf_handler.py       (PDF + .docx)
│   ├── database.py          (SQLite history)
│   ├── export_handler.py    (TXT / Markdown / PDF)
│   └── ui_components.py     (theme + components)
└── .streamlit/
    ├── config.toml
    └── secrets.toml.example
```

## Run locally
```bash
python -m venv .venv
# Windows: .venv\Scripts\activate      macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
```
Create `.streamlit/secrets.toml` (copy `secrets.toml.example`) and add your key:
```toml
GROQ_API_KEY = "gsk_your_key_here"
```
Get a free key at https://console.groq.com/keys. Then:
```bash
streamlit run app.py
```

## Configuration
| Name | Required | Meaning |
|------|----------|---------|
| `GROQ_API_KEY` | yes | Groq API key (secrets or environment variable) |
| `GROQ_MODEL` | no | Default model (default `llama-3.3-70b-versatile`). If Groq retires it, pick another in **Settings → Load models from Groq** |
| `MAX_CONTEXT_CHARS` | no | Max characters of content sent to the AI (default 18000) |
| `GITHUB_TOKEN` | no | Raises GitHub API limits (60/hour without it) |
| `RATE_LIMIT_PER_HOUR` | no | Analyses per visitor per hour (default 30) |

## Upload to GitHub
```bash
git init
git add .
git commit -m "LinkGenius AI"
git branch -M main
git remote add origin https://github.com/YOUR_USERNAME/linkgenius-ai.git
git push -u origin main
```
`.gitignore` already excludes `secrets.toml` and the database. Check that no key is in the repo before pushing.

## Deploy on Streamlit Community Cloud
1. Go to https://share.streamlit.io and sign in with GitHub.
2. **Create app** → pick your repo, branch `main`, main file `app.py`.
3. **Advanced settings → Secrets**: paste `GROQ_API_KEY = "gsk_..."` (and optional values).
4. Deploy.

## Security
Only http/https; localhost, private/reserved IPs and internal hostnames are blocked; DNS is resolved and checked; **every redirect is re-validated**; connect/read/total timeouts; response-size limits (3 MB pages, 25 MB PDFs); no authentication is bypassed; downloaded content is parsed as data and never executed; scraped text is treated as untrusted in AI prompts; API keys come only from secrets/env.

## Known limits (honest notes)
- **History is stored in SQLite on the server.** On Streamlit Community Cloud the disk is not permanent, so history can disappear when the app restarts. For permanent history, run it on a host with a persistent disk (set `LINKGENIUS_DB` to its path).
- History is tied to the private `?u=…` code in the address bar. Bookmark your URL to keep your history; don't share it.
- **YouTube transcripts** are often blocked on cloud servers. When that happens the analysis uses only the title/description and clearly says so.
- Pages that need JavaScript or a login, scanned PDFs (no OCR) and private files cannot be fully read.
- PDF export uses a built-in Latin font; for Urdu/Arabic text use the TXT or Markdown export.
- The "Paste from clipboard" button depends on browser permission; **Ctrl+V** always works.
- Favicons are shown via Google's favicon service (your browser requests the site's icon from Google).
