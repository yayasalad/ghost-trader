import json
import logging
import re

log = logging.getLogger(__name__)

_DEFAULTS = {"viable": False, "score": 0, "best_opportunity": "", "reason": "evaluation unavailable"}

def run_feasibility_prompts(market_research: str, client) -> dict:
    try:
        message = client.messages.create(
            model="claude-sonnet-4-20250514",
            max_tokens=800,
            messages=[{"role": "user", "content":
                f"Evaluate feasibility as a prompt pack product:\n\n{market_research}"}],
            system="""You are the Feasibility Evaluator for prompt pack products.
        Score the best opportunity on 5 dimensions (0 or 20 points each, max 100):
        1. Can the entire product be delivered as a text or markdown file with no images? (0 or 20)
        2. Can AI generate all prompts with zero human design work? (0 or 20)
        3. Do the prompts work standalone with no additional software dependencies? (0 or 20)
        4. Is there proven Etsy demand for this type of prompt pack? (0 or 20)
        5. Can 50+ quality prompts be generated in a single AI session? (0 or 20)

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
        log.exception("Feasibility prompts — JSON parse failed, raw: %s",
                      locals().get("raw", "")[:200])
        return dict(_DEFAULTS)
    except Exception:
        log.exception("Feasibility prompts — unexpected error")
        return dict(_DEFAULTS)
