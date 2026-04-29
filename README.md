# The Ghost Trader

An automated pipeline that researches market opportunities, generates digital
products (AI prompt packs and HTML templates), writes Etsy-ready listing copy,
and emails the results for review. Built around the Anthropic Claude API and
served as a FastAPI app.

## Features

- Two parallel product tracks (prompt packs + HTML templates) with feasibility
  scoring.
- Section-by-section Etsy listing generation (no truncation).
- Polished PDF + cover image generation via PIL and ReportLab.
- HTML viewer at `/history/view` for browsing past runs.
- Daily APScheduler job that runs the full pipeline and emails the result via
  [Resend](https://resend.com).

## Quickstart

```bash
# 1. Clone and install
git clone <this repo>
cd ghost-trader
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt   # if a requirements file is provided

# 2. Configure
cp .env.example .env
# edit .env and fill in your own keys

# 3. Run
uvicorn main:app --host 0.0.0.0 --port "${PORT:-8000}"
```

Then open `http://localhost:8000/history/view`.

## Configuration

All deployment-specific values are read from environment variables. See
[`.env.example`](.env.example) for the full list.

| Variable                  | Required | Purpose                                                          |
| ------------------------- | -------- | ---------------------------------------------------------------- |
| `ANTHROPIC_API_KEY`       | yes      | Claude API key — fails fast at startup if missing.               |
| `RESEND_API_KEY`          | for email| Resend API key.                                                  |
| `FROM_EMAIL`              | for email| Sender address registered with Resend.                           |
| `TO_EMAIL`                | for email| Recipient that receives the daily review email.                  |
| `SERVER_URL`              | no       | Public URL used to build the "View full results" link in emails. |
| `PORT`                    | no       | Port for `uvicorn` to bind to.                                   |
| `DATABASE_URL`            | no       | `sqlite:///path` URL. Default: `sqlite:///ghost_trader.db`.      |
| `OUTPUT_DIR`              | no       | Where generated PDFs/covers are written. Default: `outputs`.     |
| `NOTION_API_KEY`          | optional | Only needed if using the Notion product generator.               |
| `NOTION_PARENT_PAGE_ID`   | optional | Notion page under which products are created.                    |
| `GOOGLE_CREDENTIALS_PATH` | optional | Path to a Google service-account JSON for Drive uploads.         |
| `DRIVE_FOLDER_NAME`       | optional | Drive folder name for uploads.                                   |

If email-related env vars are missing, the pipeline still completes — it just
logs a clear warning and skips the notification rather than crashing.

## Security

**No secrets are committed to this repository.** You must supply your own:

- API keys (Anthropic, Resend, optional Notion)
- Email addresses
- Service-account credentials (if using Drive upload)

Before opening a pull request or pushing to a public fork:

1. Confirm `.env` is listed in `.gitignore` (it is).
2. Confirm `credentials/` is listed in `.gitignore` (it is).
3. `git status` should never show `.env`, `credentials/*`, `outputs/*`,
   `*.db`, or `*.log` as tracked files.
4. Run a quick check:
   ```bash
   git grep -nE 'sk-[A-Za-z0-9]|re_[A-Za-z0-9]|ANTHROPIC_API_KEY=[^=].' || echo clean
   ```

If you accidentally commit a secret, revoke it on the provider side
immediately — rewriting git history is not enough on a public fork.

## Project layout

```
.
├── main.py                  FastAPI app + routes
├── scheduler.py             Daily cron job
├── notifier.py              Resend email integration
├── database.py              SQLite persistence
├── drive_uploader.py        Optional Google Drive uploads
├── agents/                  All Claude-powered generators and evaluators
├── references/              Public competitor-analysis text used as context
├── outputs/                 Generated PDFs and covers (gitignored)
├── credentials/             Service-account JSONs (gitignored)
├── .env.example             Template for local configuration
└── .env                     Your real config (gitignored)
```

## License

MIT (or your choice — add a `LICENSE` file before publishing).
