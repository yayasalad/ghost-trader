import logging
from ._trends import fetch_trends_context
from ._etsy import scrape_etsy_multi, format_listings, analyze_competitors

log = logging.getLogger(__name__)

_TREND_KEYWORDS = ["website templates", "landing page template", "HTML portfolio template"]
_ETSY_URLS = [
    "https://www.etsy.com/search?q=html+website+template&is_digital=1",
]

def run_market_research_html(client) -> str:
    # Step 1 — Scrape Etsy competitor listings
    listings = scrape_etsy_multi(_ETSY_URLS, limit_each=10)
    log.info("HTML track — Etsy listings=%d", len(listings))

    # Step 2 — Analyze competitor patterns
    competitor_analysis = analyze_competitors(listings, "HTML website templates", client)

    # Step 3 — Google Trends
    trends = fetch_trends_context(_TREND_KEYWORDS)
    log.info("HTML track — trends fetched")

    # Step 4 — Final synthesis with all real data
    etsy_section = (
        f"=== Etsy Competitor Listings ({len(listings)} found) ===\n{format_listings(listings)}\n\n"
        f"=== Competitor Pattern Analysis ===\n{competitor_analysis}"
        if listings else
        "=== Etsy Data ===\n(unavailable — bot protection)"
    )
    context = f"=== Google Trends ===\n{trends}\n\n{etsy_section}"

    message = client.messages.create(
        model="claude-sonnet-4-20250514",
        max_tokens=1500,
        messages=[{"role": "user", "content":
            f"Using this real market data, identify 3 HTML template opportunities:\n\n{context}"}],
        system="""You are the Market Research Agent for The Ghost Trader, specialising in HTML templates.
        You have real Google Trends data AND real Etsy competitor listings with pattern analysis.
        Identify 3 profitable HTML template opportunities (self-contained, downloadable HTML/CSS/JS files).
        Ground every claim in the data provided.
        Keep response under 300 words.
        For each: product name, target audience, why it will sell (cite specific data points), price ($9-$29), competition level.
        Mark the best opportunity clearly.""",
    )
    return message.content[0].text
