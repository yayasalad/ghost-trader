import json
import re

def run_feasibility_evaluator(market_research: str, client) -> dict:
    message = client.messages.create(
        model="claude-sonnet-4-20250514",
        max_tokens=1000,
        messages=[{"role": "user", "content":
            f"Evaluate the feasibility of these digital product opportunities:\n\n{market_research}"}],
        system="""You are the Feasibility Evaluator Agent for The Ghost Trader.
        Score each opportunity in the market research on 5 dimensions (0-20 points each, max 100):

        1. Purely digital? (no physical components required) — 0 or 20
        2. AI can generate complete content without design tools? — 0 or 20
        3. Does NOT require complex visual layout (e.g. pixel-perfect dashboards)? — 0 or 20
        4. Simple output format (text, markdown, HTML, JSON, CSV)? — 0 or 20
        5. Deliverable as a single downloadable file? — 0 or 20

        Score each opportunity, pick the single highest-scoring one, and return ONLY valid JSON:
        {
          "viable": true or false,
          "score": 0-100,
          "best_opportunity": "name of the best opportunity",
          "reason": "one sentence explaining the score",
          "product_type": "notion_template" | "prompt_pack" | "html_template" | "ebook" | "spreadsheet"
        }

        viable must be true only if score >= 70.
        product_type must be exactly one of the five values listed above.""",
    )
    raw = message.content[0].text.strip()
    raw = re.sub(r"^```(?:json)?\s*", "", raw, flags=re.MULTILINE)
    raw = re.sub(r"\s*```$", "", raw, flags=re.MULTILINE)
    result = json.loads(raw)

    # Guarantee the expected shape regardless of Claude's output
    return {
        "viable": bool(result.get("viable", False)),
        "score": int(result.get("score", 0)),
        "best_opportunity": str(result.get("best_opportunity", "")),
        "reason": str(result.get("reason", "")),
        "product_type": str(result.get("product_type", "prompt_pack")),
    }
