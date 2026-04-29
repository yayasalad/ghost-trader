import json
import logging
import re

log = logging.getLogger(__name__)

_DEFAULTS = {"viable": False, "score": 0, "best_opportunity": "", "reason": "evaluation unavailable"}

def run_feasibility_html(market_research: str, client) -> dict:
    try:
        message = client.messages.create(
            model="claude-sonnet-4-20250514",
            max_tokens=800,
            messages=[{"role": "user", "content":
                f"Evaluate feasibility as an HTML template product:\n\n{market_research}"}],
            system="""You are the Feasibility Evaluator for HTML template products.
        Score the best opportunity on 5 dimensions (0 or 20 points each, max 100):
        1. Can the product be delivered as a single self-contained HTML/CSS/JS file? (0 or 20)
        2. Can AI generate the complete code with no design tools required? (0 or 20)
        3. Is it fully static — no server-side code or backend needed? (0 or 20)
        4. Is there clear Etsy demand for this type of HTML template? (0 or 20)
        5. Can the complete, polished template be generated in a single AI session? (0 or 20)

        Return ONLY valid JSON, no other text:
        {"viable": true, "score": 80, "best_opportunity": "name of best product", "reason": "one sentence"}
        viable must be true only if score >= 70.""",
        )
        raw = message.content[0].text.strip()
        raw = re.sub(r"^```(?:json)?\s*", "", raw, flags=re.MULTILINE)
        raw = re.sub(r"\s*```$", "", raw, flags=re.MULTILINE)
        result = json.loads(raw)
        return {
            "viable": bool(result.get("viable", False)),
            "score": int(result.get("score", 0)),
            "best_opportunity": str(result.get("best_opportunity", "")),
            "reason": str(result.get("reason", "")),
        }
    except json.JSONDecodeError:
        log.exception("Feasibility HTML — JSON parse failed, raw: %s",
                      locals().get("raw", "")[:200])
        return dict(_DEFAULTS)
    except Exception:
        log.exception("Feasibility HTML — unexpected error")
        return dict(_DEFAULTS)
