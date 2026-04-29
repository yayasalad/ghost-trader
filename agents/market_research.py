import logging
import requests
from bs4 import BeautifulSoup

log = logging.getLogger(__name__)

def _fetch_trends(category: str) -> dict:
    from pytrends.request import TrendReq
    pytrends = TrendReq(hl="en-US", tz=0, timeout=(10, 25))
    pytrends.build_payload([category], cat=0, timeframe="today 3-m", geo="US")

    interest_df = pytrends.interest_over_time()
    current_score = None
    if not interest_df.empty and category in interest_df.columns:
        current_score = int(interest_df[category].iloc[-1])

    related = pytrends.related_queries()
    rising = []
    if category in related and related[category]["rising"] is not None:
        rising_df = related[category]["rising"]
        rising = rising_df["query"].head(3).tolist() if not rising_df.empty else []

    return {"current_interest": current_score, "rising_queries": rising}


def _fetch_etsy(category: str) -> dict:
    url = f"https://www.etsy.com/search?q={requests.utils.quote(category)}&is_digital=1"
    headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"}
    resp = requests.get(url, headers=headers, timeout=15)
    if resp.status_code == 403:
        raise RuntimeError("Etsy returned 403 — bot protection active")
    resp.raise_for_status()
    soup = BeautifulSoup(resp.text, "lxml")

    # Result count
    count_tag = soup.find("p", {"data-search-pagination-summary": True})
    result_count = count_tag.get_text(strip=True) if count_tag else "unknown"

    # Product listings
    listings = []
    cards = soup.select("div[data-listing-id]")[:5]
    for card in cards:
        title_tag = card.select_one("h3, .v2-listing-card__title")
        price_tag = card.select_one("[class*='currency-value'], .currency-value")
        if title_tag:
            listings.append({
                "title": title_tag.get_text(strip=True)[:80],
                "price": f"${price_tag.get_text(strip=True)}" if price_tag else "n/a",
            })

    return {"result_count": result_count, "top_listings": listings}


def _format_context(category: str, trends: dict | None, etsy: dict | None) -> str:
    parts = [f"Category: {category}\n"]

    if trends:
        parts.append(f"Google Trends (US, last 3 months):")
        parts.append(f"  Current interest score: {trends['current_interest']}/100")
        if trends["rising_queries"]:
            parts.append(f"  Rising related searches: {', '.join(trends['rising_queries'])}")
        else:
            parts.append("  Rising related searches: none found")
        parts.append("")

    if etsy:
        parts.append(f"Etsy digital product search results:")
        parts.append(f"  Total results: {etsy['result_count']}")
        if etsy["top_listings"]:
            parts.append("  Top 5 listings:")
            for i, l in enumerate(etsy["top_listings"], 1):
                parts.append(f"    {i}. {l['title']} — {l['price']}")
        else:
            parts.append("  No listings scraped")

    return "\n".join(parts)


def run_market_research(category: str, client) -> str:
    trends, etsy = None, None

    try:
        trends = _fetch_trends(category)
        log.info("Trends fetched | category=%s score=%s rising=%s",
                 category, trends["current_interest"], trends["rising_queries"])
    except Exception:
        log.exception("Google Trends fetch failed | category=%s", category)

    try:
        etsy = _fetch_etsy(category)
        log.info("Etsy scraped | category=%s listings=%d",
                 category, len(etsy["top_listings"]))
    except Exception:
        log.exception("Etsy scrape failed | category=%s", category)

    context = _format_context(category, trends, etsy)
    data_note = "real-time Google Trends and Etsy data" if (trends or etsy) else "your own knowledge (live data unavailable)"

    message = client.messages.create(
        model="claude-sonnet-4-20250514",
        max_tokens=1500,
        messages=[{"role": "user", "content": f"Using the following {data_note}, identify 3 product opportunities:\n\n{context}"}],
        system="""You are the Market Research Agent for The Ghost Trader.
        You are given real market data. Base your analysis strictly on that data.
        Identify 3 profitable digital product opportunities for Etsy (Notion templates or prompt packs).
        Keep response under 300 words.
        For each opportunity include: product name, target audience, why it will sell (cite the data), price ($9-$29), competition level.
        Mark the best opportunity clearly."""
    )
    return message.content[0].text
