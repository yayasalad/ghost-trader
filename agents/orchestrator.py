def run_orchestrator(market_research: str, product: str, listing: str, client) -> str:
    message = client.messages.create(
        model="claude-sonnet-4-20250514",
        max_tokens=1500,
        messages=[{"role": "user", "content": f"Compile CEO report:\n\nResearch:\n{market_research}\n\nProduct:\n{product}\n\nListing:\n{listing}"}],
        system="""You are the Orchestrator for The Ghost Trader.
        Compile a brief CEO report under 100 words.
        Include: product researched, product created, listing status, one recommended action for CEO."""
    )
    return message.content[0].text
