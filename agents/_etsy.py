import logging
import requests
from bs4 import BeautifulSoup

log = logging.getLogger(__name__)

_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
    "Accept-Language": "en-US,en;q=0.9",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/webp,*/*;q=0.8",
}

def _scrape_one(url: str, limit: int) -> list[dict]:
    resp = requests.get(url, headers=_HEADERS, timeout=15)
    if resp.status_code == 403:
        raise RuntimeError(f"Etsy 403 — bot protection on {url}")
    resp.raise_for_status()
    soup = BeautifulSoup(resp.text, "lxml")

    results = []
    for card in soup.select("div[data-listing-id]")[:limit]:
        title_tag  = card.select_one("h3, .v2-listing-card__title")
        price_tag  = card.select_one("[class*='currency-value'], .currency-value")
        review_tag = card.select_one("[class*='review'], [class*='rating']")
        if not title_tag:
            continue
        results.append({
            "title":   title_tag.get_text(strip=True)[:100],
            "price":   f"${price_tag.get_text(strip=True)}" if price_tag else "n/a",
            "reviews": review_tag.get_text(strip=True) if review_tag else "n/a",
        })
    return results


def scrape_etsy_multi(urls: list[str], limit_each: int = 10) -> list[dict]:
    """Scrape multiple Etsy search URLs. Deduplicates by title. Fails silently per URL."""
    combined, seen = [], set()
    for url in urls:
        try:
            listings = _scrape_one(url, limit_each)
            for l in listings:
                if l["title"] not in seen:
                    seen.add(l["title"])
                    combined.append(l)
            log.info("Etsy scraped | url=%s found=%d", url, len(listings))
        except Exception:
            log.warning("Etsy scrape failed | url=%s", url)
    return combined


def format_listings(listings: list[dict]) -> str:
    if not listings:
        return "(no listings extracted)"
    return "\n".join(
        f"  {i}. {l['title']} — {l['price']} | reviews: {l['reviews']}"
        for i, l in enumerate(listings, 1)
    )


def analyze_competitors(listings: list[dict], niche: str, client) -> str:
    """Ask Claude to identify patterns from real Etsy listings."""
    if not listings:
        return "(no Etsy data — skipping competitor analysis)"
    message = client.messages.create(
        model="claude-sonnet-4-20250514",
        max_tokens=600,
        messages=[{"role": "user", "content":
            f"Analyze these real Etsy listings for {niche}:\n\n{format_listings(listings)}"}],
        system="""You are a competitor analysis specialist for digital product sellers.
        From the listings provided, identify:
        1. Most common title formats and recurring keywords
        2. Price range distribution (low / mid / high)
        3. Most popular topics and niches represented
        4. Gaps — what is missing or underserved in this market
        5. Recommended title format based on what the top sellers use
        Be specific and data-driven. Under 200 words.""",
    )
    return message.content[0].text
