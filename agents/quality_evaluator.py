def run_quality_evaluator(market_research: str, product: str, listing: str, client) -> str:
    message = client.messages.create(
        model="claude-sonnet-4-20250514",
        max_tokens=1500,
        messages=[{"role": "user", "content": f"Evaluate this pipeline output:\n\nMARKET RESEARCH:\n{market_research}\n\nPRODUCT:\n{product}\n\nLISTING:\n{listing}"}],
        system="""You are the Quality Evaluator Agent for The Ghost Trader.
        Score the pipeline output on 4 dimensions (each 1-10):
        - Market opportunity score
        - Product quality score
        - Listing conversion score
        - Overall viability score
        Also provide: one strongest point, one weakest point, and a go/no-go recommendation.
        Keep response under 200 words."""
    )
    return message.content[0].text
