import logging
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger

from database import save_run
from notifier import send_notification

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger(__name__)

CATEGORIES = [
    "notion templates",
    "prompt packs",
    "excel templates",
    "study guides",
    "social media templates",
]

_scheduler = BackgroundScheduler(timezone="UTC")

def _next_category() -> str:
    day_index = datetime.now(timezone.utc).timetuple().tm_yday
    return CATEGORIES[day_index % len(CATEGORIES)]

def _extract_file_path(text: str) -> str:
    import re
    m = re.search(r'file_path:\s*(\S+)', text or "")
    return m.group(1) if m else ""

def _extract_cover_path(text: str) -> str:
    import re
    m = re.search(r'cover_path:\s*(\S+)', text or "")
    return m.group(1) if m else ""

def run_scheduled_pipeline(client):
    from agents import (
        run_market_research_prompts, run_feasibility_prompts, run_prompt_pack_generator,
        run_market_research_html, run_feasibility_html, run_html_template_generator,
        run_copywriter, run_orchestrator, run_quality_evaluator, run_pricing_strategist,
    )

    def track_a():
        mr = run_market_research_prompts(client)
        f  = run_feasibility_prompts(mr, client)
        p  = run_prompt_pack_generator(f["best_opportunity"], client) if f["viable"] else None
        return {"market_research": mr, "feasibility": f, "product": p}

    def track_b():
        mr = run_market_research_html(client)
        f  = run_feasibility_html(mr, client)
        p  = run_html_template_generator(f["best_opportunity"], client) if f["viable"] else None
        return {"market_research": mr, "feasibility": f, "product": p}

    category = _next_category()
    log.info("Scheduled pipeline starting | category=%s", category)
    try:
        with ThreadPoolExecutor(max_workers=2) as executor:
            fa = executor.submit(track_a)
            fb = executor.submit(track_b)
            a = fa.result()
            b = fb.result()

        if not a["feasibility"]["viable"] and not b["feasibility"]["viable"]:
            log.info("No viable opportunity | category=%s", category)
            return

        listing, selected_track = run_copywriter(
            a["product"], a["feasibility"],
            b["product"], b["feasibility"],
            client,
        )
        winning = a if selected_track == "A" else b
        product = winning["product"]
        market_research = winning["market_research"]

        quality_evaluation = run_quality_evaluator(market_research, product, listing, client)
        pricing_strategy   = run_pricing_strategist(market_research, product, client)
        report             = run_orchestrator(market_research, product, listing, client)

        run_id = save_run(category, market_research, product, listing, report,
                          quality_evaluation, pricing_strategy)
        log.info("Scheduled pipeline complete | category=%s selected_track=%s", category, selected_track)
        product_name = product.splitlines()[0].strip()
        file_path  = _extract_file_path(product)
        cover_path = _extract_cover_path(product)
        send_notification(category, product_name, listing, run_id, file_path, cover_path)
    except Exception:
        log.exception("Scheduled pipeline failed | category=%s", category)

def start(client):
    _scheduler.add_job(
        run_scheduled_pipeline,
        trigger=CronTrigger(hour=9, minute=0, timezone="UTC"),
        args=[client],
        id="daily_pipeline",
        replace_existing=True,
    )
    _scheduler.start()
    log.info("Scheduler started — daily pipeline runs at 09:00 UTC")

def get_status() -> dict:
    job = _scheduler.get_job("daily_pipeline")
    if job is None:
        return {"running": False, "next_run": None, "next_category": None}
    return {
        "running": _scheduler.running,
        "next_run": job.next_run_time.isoformat() if job.next_run_time else None,
        "next_category": _next_category(),
    }
