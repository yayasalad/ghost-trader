import logging
import os
import re
import zipfile
from datetime import datetime

log = logging.getLogger(__name__)

OUTPUT_DIR = os.getenv("OUTPUT_DIR", "outputs")


# ── Helpers ───────────────────────────────────────────────────────────────────

def _slugify(name: str) -> str:
    s = re.sub(r'[^\w\s-]', '', name.lower().strip())
    s = re.sub(r'[\s_]+', '-', s)[:40].strip('-')
    return f"{s}-{datetime.now().strftime('%Y%m%d%H%M%S')}"


def _extract_html(text: str) -> str | None:
    for marker in ('<!DOCTYPE html>', '<!doctype html>'):
        idx = text.find(marker)
        if idx != -1:
            return text[idx:]
    return None


def _save_html_zip(html_content: str, slug: str) -> str:
    os.makedirs(OUTPUT_DIR, exist_ok=True)
    html_path = os.path.join(OUTPUT_DIR, f"{slug}.html")
    zip_path  = os.path.join(OUTPUT_DIR, f"{slug}.zip")

    with open(html_path, 'w', encoding='utf-8') as f:
        f.write(html_content)

    with zipfile.ZipFile(zip_path, 'w', zipfile.ZIP_DEFLATED) as zf:
        zf.write(html_path, f"{slug}.html")

    log.info("HTML saved | html=%s zip=%s", html_path, zip_path)
    return zip_path


# ── Entry point ───────────────────────────────────────────────────────────────

def run_html_template_generator(best_opportunity: str, client) -> str:
    log.info("HTML template generator | opportunity=%s", best_opportunity[:80])
    message = client.messages.create(
        model="claude-sonnet-4-20250514",
        max_tokens=4000,
        messages=[{"role": "user", "content":
            f"Create a complete, sellable HTML template for this opportunity:\n\n{best_opportunity}"}],
        system="""You are the HTML Template Generator for The Ghost Trader.
        Create a polished, single-file HTML template to sell on Etsy.

        Output format:
        First, a short product summary (3-5 lines):
        Product: [name]
        Description: [one sentence]
        Features: [comma-separated list of 5 key features]
        Use case: [who buys this and why]

        Then output the complete HTML file, starting with <!DOCTYPE html>.

        Requirements for the HTML file:
        - Fully self-contained: all CSS in <style> tags, all JS in <script> tags, no external dependencies
        - Professional, modern design using clean CSS (flexbox/grid, good typography, neutral palette)
        - Mobile responsive with a viewport meta tag and media queries
        - Realistic placeholder content that demonstrates the template purpose clearly
        - Clear comments marking sections the buyer should customise
        - Well-structured semantic HTML (header, main, footer, nav where appropriate)
        - At least 3 distinct sections relevant to the template type
        - Minimum 150 lines of HTML

        Do not truncate. Output the complete file.""",
    )
    text = message.content[0].text

    try:
        html_content = _extract_html(text)
        if not html_content:
            raise ValueError("No <!DOCTYPE html> found in output")

        # Derive product name from the summary block for the slug
        m = re.search(r'^Product:\s*(.+)$', text, re.MULTILINE)
        product_name = m.group(1).strip() if m else "html-template"
        slug = _slugify(product_name)

        zip_path = _save_html_zip(html_content, slug)
        filename = os.path.basename(zip_path)
        log.info("ZIP ready | file=%s", filename)

        return f"{text}\n\ndownload_url: /download/{filename}\nfile_path: {zip_path}"
    except Exception:
        log.exception("HTML file generation failed — returning text only")
        return text
