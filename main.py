import html as html_lib
import logging
import mimetypes
import os
import re
from concurrent.futures import ThreadPoolExecutor
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse
from pydantic import BaseModel
import anthropic
from dotenv import load_dotenv
from agents import (
    run_market_research_prompts, run_feasibility_prompts, run_prompt_pack_generator,
    run_market_research_html, run_feasibility_html, run_html_template_generator,
    run_copywriter, run_orchestrator, run_quality_evaluator, run_pricing_strategist,
)
from database import init_db, save_run, get_recent_runs
from notifier import send_notification
import scheduler

load_dotenv()
log = logging.getLogger(__name__)

app = FastAPI()

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

init_db()

OUTPUT_DIR = os.getenv("OUTPUT_DIR", "outputs")
os.makedirs(OUTPUT_DIR, exist_ok=True)

_ANTHROPIC_KEY = os.getenv("ANTHROPIC_API_KEY")
if not _ANTHROPIC_KEY:
    raise RuntimeError(
        "ANTHROPIC_API_KEY is not set. Copy .env.example to .env and provide your key."
    )
client = anthropic.Anthropic(api_key=_ANTHROPIC_KEY)

scheduler.start(client)


# ── Shared helpers ────────────────────────────────────────────────────────────

_FAILED_FEASIBILITY = {"viable": False, "score": 0, "best_opportunity": "", "reason": "track failed"}

# Length cap for the short_description preview field. The full_description is
# always returned in full alongside it.
_SHORT_DESCRIPTION_CHARS = 280


def _extract_file_path(text: str) -> str:
    import re
    m = re.search(r'file_path:\s*(\S+)', text or "")
    return m.group(1) if m else ""

def _extract_cover_path(text: str) -> str:
    import re
    m = re.search(r'cover_path:\s*(\S+)', text or "")
    return m.group(1) if m else ""


def _parse_listing(listing: str) -> dict:
    """Split a copywriter listing string into structured fields.

    Returns full_description verbatim plus a short_description preview. The
    full description is NEVER truncated — short_description exists only as a
    convenience for callers that want a card-sized preview.
    """
    import re

    if not listing:
        return {
            "title": "",
            "full_description": "",
            "short_description": "",
            "tags": [],
            "price": "",
            "description_length": {"chars": 0, "words": 0},
        }

    t  = re.search(r'^TITLE:\s*(.+?)\s*$',                    listing, re.MULTILINE)
    d  = re.search(r'^DESCRIPTION:\s*(.+?)(?=\n\nTAGS:|\Z)', listing, re.MULTILINE | re.DOTALL)
    g  = re.search(r'^TAGS:\s*(.+?)\s*$',                     listing, re.MULTILINE)
    p  = re.search(r'^PRICE:\s*(.+?)\s*$',                     listing, re.MULTILINE)

    full = (d.group(1).strip() if d else "").strip()
    short = full[:_SHORT_DESCRIPTION_CHARS].rstrip()
    if len(full) > _SHORT_DESCRIPTION_CHARS:
        short = short.rstrip(" .,;:") + "…"

    tags_raw = g.group(1).strip() if g else ""
    tags = [s.strip() for s in tags_raw.split(",") if s.strip()] if tags_raw else []

    return {
        "title":             t.group(1).strip() if t else "",
        "full_description":  full,
        "short_description": short,
        "tags":              tags,
        "price":             p.group(1).strip() if p else "",
        "description_length": {"chars": len(full), "words": len(full.split())},
    }


def _attach_listing_fields(payload: dict) -> dict:
    """Inject listing_parsed + log the description length on a response dict."""
    listing = payload.get("listing", "")
    parsed = _parse_listing(listing)
    payload["listing_parsed"] = parsed
    log.info(
        "API response listing | title=%r desc_chars=%d desc_words=%d tags=%d price=%s",
        parsed["title"],
        parsed["description_length"]["chars"],
        parsed["description_length"]["words"],
        len(parsed["tags"]),
        parsed["price"],
    )
    return payload

def _run_track_a(client) -> dict:
    try:
        market_research = run_market_research_prompts(client)
        feasibility = run_feasibility_prompts(market_research, client)
        product = run_prompt_pack_generator(feasibility["best_opportunity"], client) if feasibility["viable"] else None
        return {"market_research": market_research, "feasibility": feasibility, "product": product}
    except Exception:
        log.exception("Track A failed")
        return {"market_research": None, "feasibility": dict(_FAILED_FEASIBILITY), "product": None, "error": "Track A failed"}

def _run_track_b(client) -> dict:
    try:
        market_research = run_market_research_html(client)
        feasibility = run_feasibility_html(market_research, client)
        product = run_html_template_generator(feasibility["best_opportunity"], client) if feasibility["viable"] else None
        return {"market_research": market_research, "feasibility": feasibility, "product": product}
    except Exception:
        log.exception("Track B failed")
        return {"market_research": None, "feasibility": dict(_FAILED_FEASIBILITY), "product": None, "error": "Track B failed"}

def _shared_tail(market_research: str, product: str, category: str) -> dict:
    """Run copywriter → quality → pricing → orchestrator → save. Returns tail fields."""
    listing, _ = run_copywriter(product, {"score": 100}, None, {"score": -1}, client)
    quality_evaluation = run_quality_evaluator(market_research, product, listing, client)
    pricing_strategy = run_pricing_strategist(market_research, product, client)
    report = run_orchestrator(market_research, product, listing, client)
    run_id = save_run(category, market_research, product, listing, report, quality_evaluation, pricing_strategy)
    return {
        "run_id": run_id,
        "listing": listing,
        "quality_evaluation": quality_evaluation,
        "pricing_strategy": pricing_strategy,
        "report": report,
    }


# ── Pipeline executors ────────────────────────────────────────────────────────

def _execute_prompts_pipeline() -> dict:
    track_a = _run_track_a(client)
    if not track_a["feasibility"]["viable"]:
        return {"track_a": track_a, "status": "No viable prompt pack opportunity found"}
    tail = _shared_tail(track_a["market_research"], track_a["product"], "prompts")
    product = track_a["product"] or ""
    send_notification(
        category="prompts",
        product_name=product.splitlines()[0].strip(),
        listing_preview=tail.get("listing", ""),
        run_id=tail.get("run_id", 0),
        file_path=_extract_file_path(product),
        cover_path=_extract_cover_path(product),
    )
    return _attach_listing_fields({"track_a": track_a, **tail})


def _execute_html_pipeline() -> dict:
    track_b = _run_track_b(client)
    if not track_b["feasibility"]["viable"]:
        return {"track_b": track_b, "status": "No viable HTML template opportunity found"}
    tail = _shared_tail(track_b["market_research"], track_b["product"], "html")
    product = track_b["product"] or ""
    send_notification(
        category="html",
        product_name=product.splitlines()[0].strip(),
        listing_preview=tail.get("listing", ""),
        run_id=tail.get("run_id", 0),
        file_path=_extract_file_path(product),
        cover_path=_extract_cover_path(product),
    )
    return _attach_listing_fields({"track_b": track_b, **tail})


def _execute_pipeline() -> dict:
    """Both tracks in parallel — used by scheduler and the combined endpoint."""
    with ThreadPoolExecutor(max_workers=2) as executor:
        future_a = executor.submit(_run_track_a, client)
        future_b = executor.submit(_run_track_b, client)
        track_a = future_a.result()
        track_b = future_b.result()

    if not track_a["feasibility"]["viable"] and not track_b["feasibility"]["viable"]:
        return {
            "track_a": track_a,
            "track_b": track_b,
            "status": "No viable opportunity found this run",
        }

    listing, selected_track = run_copywriter(
        track_a["product"], track_a["feasibility"],
        track_b["product"], track_b["feasibility"],
        client,
    )

    winning = track_a if selected_track == "A" else track_b
    product = winning["product"]
    market_research = winning["market_research"]

    quality_evaluation = run_quality_evaluator(market_research, product, listing, client)
    pricing_strategy = run_pricing_strategist(market_research, product, client)
    report = run_orchestrator(market_research, product, listing, client)
    save_run("auto", market_research, product, listing, report, quality_evaluation, pricing_strategy)

    return _attach_listing_fields({
        "track_a": track_a,
        "track_b": track_b,
        "selected_track": selected_track,
        "listing": listing,
        "quality_evaluation": quality_evaluation,
        "pricing_strategy": pricing_strategy,
        "report": report,
    })


# ── Routes ────────────────────────────────────────────────────────────────────

class RunRequest(BaseModel):
    category: str = "digital products"  # kept for backwards compatibility, ignored

@app.get("/")
def root():
    return {"status": "Ghost Trader API is running"}

@app.post("/run-pipeline")
def run_pipeline(request: RunRequest = None):
    return _execute_pipeline()

@app.get("/run-pipeline")
def run_pipeline_get():
    return _execute_pipeline()

@app.post("/run-pipeline/prompts")
def run_pipeline_prompts():
    return _execute_prompts_pipeline()

@app.post("/run-pipeline/html")
def run_pipeline_html():
    return _execute_html_pipeline()

@app.get("/history")
def history():
    rows = get_recent_runs()
    out = []
    total_desc_chars = 0
    for row in rows:
        parsed = _parse_listing(row.get("listing", ""))
        total_desc_chars += parsed["description_length"]["chars"]
        out.append({**row, "listing_parsed": parsed})
    log.info("API /history | rows=%d total_desc_chars=%d", len(out), total_desc_chars)
    return out

@app.get("/scheduler/status")
def scheduler_status():
    return scheduler.get_status()

@app.get("/download/{filename}")
def download_file(filename: str):
    safe_name = os.path.basename(filename)          # strip any path traversal
    filepath  = os.path.join(OUTPUT_DIR, safe_name)
    if not os.path.isfile(filepath):
        raise HTTPException(status_code=404, detail="File not found")
    mime, _ = mimetypes.guess_type(safe_name)
    return FileResponse(
        filepath,
        media_type=mime or "application/octet-stream",
        headers={"Content-Disposition": f'attachment; filename="{safe_name}"'},
    )


# Inline asset serving (no Content-Disposition: attachment) so cover images
# can be embedded in <img> tags from /history/view.
@app.get("/asset/{filename}")
def asset_inline(filename: str):
    safe_name = os.path.basename(filename)
    filepath  = os.path.join(OUTPUT_DIR, safe_name)
    if not os.path.isfile(filepath):
        raise HTTPException(status_code=404, detail="Asset not found")
    mime, _ = mimetypes.guess_type(safe_name)
    return FileResponse(filepath, media_type=mime or "application/octet-stream")


# ── HTML viewer ──────────────────────────────────────────────────────────────

_HISTORY_VIEW_RENDERS = 0

_VIEW_CSS = """
*,*::before,*::after { box-sizing: border-box; }
body { margin: 0; font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
       background: #f5f5f7; color: #1a1a2e; line-height: 1.5; }
.page { max-width: 1100px; margin: 0 auto; padding: 32px 24px 80px; }
.page-header h1 { margin: 0 0 4px; font-size: 28px; }
.page-header p  { margin: 0 0 28px; color: #6b6b80; font-size: 14px; }
.card { display: grid; grid-template-columns: 220px 1fr; gap: 22px;
        background: #fff; border: 1px solid #e4e4ec; border-radius: 12px;
        padding: 20px; margin-bottom: 22px;
        box-shadow: 0 1px 3px rgba(0,0,0,0.04); }
.card .cover { display: block; border-radius: 8px; overflow: hidden;
               background: #1a1a2e; aspect-ratio: 4 / 5; }
.card .cover img { width: 100%; height: 100%; object-fit: cover; display: block; }
.card .cover.placeholder { display: flex; align-items: center; justify-content: center;
                            color: #fff; font-size: 12px; opacity: 0.55; }
.card .meta { font-size: 12px; color: #8a8a9c; text-transform: uppercase;
              letter-spacing: 0.6px; margin-bottom: 6px; }
.card h2   { margin: 0 0 10px; font-size: 19px; line-height: 1.35; color: #1a1a2e; }
.card .short { margin: 0 0 14px; color: #2d2d3d; }
.row { display: flex; flex-wrap: wrap; gap: 10px 18px; align-items: center;
       margin-bottom: 14px; }
.price { font-weight: 700; color: #e94560; font-size: 16px; }
.tags  { list-style: none; padding: 0; margin: 0; display: flex; flex-wrap: wrap; gap: 6px; }
.tag   { background: #eef0f5; color: #4a4a60; border-radius: 999px;
         padding: 2px 10px; font-size: 12px; }
.actions { display: flex; gap: 10px; flex-wrap: wrap; margin-bottom: 12px; }
.btn { display: inline-block; padding: 7px 14px; border-radius: 8px;
       font-size: 13px; font-weight: 600; text-decoration: none;
       background: #1a1a2e; color: #fff; }
.btn.secondary { background: #fff; color: #1a1a2e; border: 1px solid #d9d9e0; }
.btn:hover     { opacity: 0.9; }
details { margin-top: 8px; }
details + details { margin-top: 4px; }
summary { cursor: pointer; font-size: 13px; color: #4a4a60; font-weight: 600;
          padding: 6px 0; list-style: revert; }
summary:hover { color: #1a1a2e; }
.full { white-space: pre-wrap; word-wrap: break-word; background: #f9f9fb;
        border: 1px solid #e4e4ec; border-radius: 8px; padding: 14px;
        font-size: 13px; color: #2d2d3d; margin-top: 8px;
        max-height: 520px; overflow: auto; }
dl.raw { margin: 8px 0 0; padding: 12px 14px; background: #f9f9fb;
         border: 1px solid #e4e4ec; border-radius: 8px; font-size: 13px; }
dl.raw dt { font-weight: 700; color: #1a1a2e; margin-top: 6px; }
dl.raw dt:first-child { margin-top: 0; }
dl.raw dd { margin: 2px 0 0; color: #2d2d3d; word-break: break-word; }
.empty { background: #fff; border: 1px dashed #d9d9e0; border-radius: 12px;
         padding: 60px 20px; text-align: center; color: #8a8a9c; }
@media (max-width: 720px) {
  .card { grid-template-columns: 1fr; }
  .card .cover { max-width: 280px; }
}
"""


def _render_card(row: dict) -> str:
    parsed = _parse_listing(row.get("listing", ""))
    product_text = row.get("product", "") or ""
    file_path  = _extract_file_path(product_text)
    cover_path = _extract_cover_path(product_text)
    download_url = f"/download/{os.path.basename(file_path)}" if file_path else ""
    cover_url    = (f"/asset/{os.path.basename(cover_path)}"
                    if cover_path and os.path.isfile(cover_path) else "")

    title = parsed["title"] or row.get("category") or f"Run #{row.get('id')}"
    short = parsed["short_description"] or "(no description generated)"
    full  = parsed["full_description"]  or "(empty)"
    price = parsed["price"]
    tags  = parsed["tags"]

    esc = html_lib.escape

    cover_block = (
        f'<a class="cover" href="{esc(cover_url)}" target="_blank" rel="noopener">'
        f'<img src="{esc(cover_url)}" alt="Cover image"></a>'
        if cover_url else
        '<div class="cover placeholder">no cover</div>'
    )

    tags_block = (
        '<ul class="tags">'
        + "".join(f'<li class="tag">{esc(t)}</li>' for t in tags)
        + "</ul>"
        if tags else ""
    )

    actions = []
    if download_url:
        actions.append(f'<a class="btn" href="{esc(download_url)}">Download</a>')
    if cover_url:
        actions.append(f'<a class="btn secondary" href="{esc(cover_url)}" target="_blank" rel="noopener">View cover</a>')
    actions_block = f'<div class="actions">{"".join(actions)}</div>' if actions else ""

    price_block = f'<span class="price">${esc(price)}</span>' if price else ""

    raw_tags_csv = ", ".join(tags)
    return f"""
<article class="card">
  {cover_block}
  <div class="body">
    <div class="meta">Run #{esc(str(row.get('id', '?')))} · {esc(row.get('category', ''))} · {esc(row.get('created_at', ''))}</div>
    <h2>{esc(title)}</h2>
    <p class="short">{esc(short)}</p>
    <div class="row">
      {price_block}
      {tags_block}
    </div>
    {actions_block}
    <details>
      <summary>Show full description ({parsed['description_length']['words']} words / {parsed['description_length']['chars']} chars)</summary>
      <div class="full">{esc(full)}</div>
    </details>
    <details>
      <summary>Show raw Etsy fields</summary>
      <dl class="raw">
        <dt>Title</dt><dd>{esc(parsed['title'])}</dd>
        <dt>Tags</dt><dd>{esc(raw_tags_csv) if raw_tags_csv else '<em>(none)</em>'}</dd>
        <dt>Price</dt><dd>{esc(price) if price else '<em>(none)</em>'}</dd>
      </dl>
    </details>
  </div>
</article>
"""


@app.get("/history/view", response_class=HTMLResponse)
def history_view():
    """Lightweight HTML viewer for recent pipeline runs.
    Reuses /history's data model — does not change the JSON endpoint.
    """
    global _HISTORY_VIEW_RENDERS
    _HISTORY_VIEW_RENDERS += 1
    rows = get_recent_runs()
    cards = "".join(_render_card(row) for row in rows) if rows else (
        '<div class="empty">No runs yet — kick off a pipeline first.</div>'
    )
    log.info("API /history/view rendered | rows=%d total_renders=%d",
             len(rows), _HISTORY_VIEW_RENDERS)
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>The Ghost Trader — Recent Runs</title>
<style>{_VIEW_CSS}</style>
</head>
<body>
<main class="page">
  <header class="page-header">
    <h1>The Ghost Trader — Recent Runs</h1>
    <p>{len(rows)} run(s) shown · <a href="/history">view raw JSON</a></p>
  </header>
  {cards}
</main>
</body>
</html>"""
