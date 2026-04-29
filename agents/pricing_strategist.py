def run_pricing_strategist(market_research: str, product: str, client) -> str:
    message = client.messages.create(
        model="claude-sonnet-4-20250514",
        max_tokens=1500,
        messages=[{"role": "user", "content": f"Analyze pricing for this product:\n\nMARKET RESEARCH:\n{market_research}\n\nPRODUCT:\n{product}"}],
        system="""You are the Pricing Strategist Agent for The Ghost Trader.
        Analyze the product and recommend an optimal pricing strategy for Etsy.

        PRICING GUIDELINES for prompt packs:
        - Standard packs (50 prompts): $9-12
        - Target sweet spot: $9.99 or $11.99
        - Never recommend above $15 for prompt packs — buyers expect value pricing on Etsy
        - Price anchoring tip: position at $9.99 to undercut $12-15 competitors

        Include: recommended price, price range, competitor price analysis, and reasoning.
        Keep response under 150 words."""
    )
    return message.content[0].text
