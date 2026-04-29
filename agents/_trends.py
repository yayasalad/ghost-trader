import logging
log = logging.getLogger(__name__)

def fetch_trends_context(keywords: list[str]) -> str:
    """Fetch Google Trends for up to 5 keywords and return a formatted string."""
    try:
        from pytrends.request import TrendReq
        pytrends = TrendReq(hl="en-US", tz=0, timeout=(10, 25))
        kws = keywords[:5]
        pytrends.build_payload(kws, cat=0, timeframe="today 3-m", geo="US")
        df = pytrends.interest_over_time()

        lines = ["Google Trends (US, last 3 months):"]
        top_kw, top_score = None, -1
        for kw in kws:
            if not df.empty and kw in df.columns:
                score = int(df[kw].iloc[-1])
                lines.append(f'  "{kw}": {score}/100')
                if score > top_score:
                    top_score, top_kw = score, kw
            else:
                lines.append(f'  "{kw}": no data')

        if top_kw:
            try:
                related = pytrends.related_queries()
                rdata = related.get(top_kw, {}).get("rising")
                if rdata is not None and not rdata.empty:
                    rising = rdata["query"].head(3).tolist()
                    lines.append(f'  Rising for "{top_kw}": {", ".join(rising)}')
            except Exception:
                pass

        log.info("Trends fetched | keywords=%s", kws)
        return "\n".join(lines)
    except Exception:
        log.exception("Trends fetch failed | keywords=%s", keywords)
        return "(Google Trends unavailable — use market knowledge)"
