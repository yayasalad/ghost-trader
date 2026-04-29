import logging
import re

log = logging.getLogger(__name__)

MODEL = "claude-sonnet-4-20250514"


# ── Helpers to read the upstream product trailer ─────────────────────────────

def _count_prompts(product_text: str) -> int:
    if not product_text:
        return 0
    m = re.search(r'^prompt_count:\s*(\d+)\s*$', product_text, re.MULTILINE)
    if m:
        return int(m.group(1))
    m = re.search(r'^#\s+(\d+)\b', product_text, re.MULTILINE)
    if m:
        return int(m.group(1))
    return len(re.findall(r'^###\s+Prompt\s+\d+', product_text, re.MULTILINE))


def _extract_product_name(product_text: str) -> str:
    if not product_text:
        return "AI Prompt Pack"
    m = re.search(r'^product_name:\s*(.+)$', product_text, re.MULTILINE)
    if m:
        return m.group(1).strip()
    m = re.search(r'^#\s+(.+)$', product_text, re.MULTILINE)
    return m.group(1).strip() if m else "AI Prompt Pack"


# ── Section generation ────────────────────────────────────────────────────────

_SECTION_SYSTEM = (
    "You write polished, complete, ready-to-paste Etsy listing copy. "
    "Write in confident, plain English aimed at the buyer. "
    "Never truncate. Do not add emojis unless explicitly asked. "
    "Return only the requested section body — no headings, no preamble, no sign-off."
)


def _generate_section(client, section_name: str, instruction: str, context: str) -> str:
    msg = client.messages.create(
        model=MODEL,
        max_tokens=900,
        system=_SECTION_SYSTEM,
        messages=[{"role": "user", "content": (
            f"PRODUCT CONTEXT:\n{context}\n\n"
            f"Write only the '{section_name}' section of an Etsy listing description.\n"
            f"{instruction}\n\n"
            f"Return only the section body — plain text or simple markdown. "
            f"Do not include the section heading, do not say 'here is...', do not include any other section."
        )}],
    )
    return msg.content[0].text.strip()


def _build_description(client, prompt_count: int, product_name: str, product_summary: str) -> str:
    context = (
        f"Product name: {product_name}\n"
        f"Prompt count: {prompt_count}\n\n"
        f"Full product details:\n{product_summary[:3500]}"
    )

    sections = [
        ("Opening Hook",
         "Write 4–6 sentences. Open by naming a specific frustration the buyer faces, then promise a clear "
         "outcome they'll get from this pack. Speak directly to the reader. End with a hook into the rest of the listing."),
        ("What's Included",
         f"Write a bulleted breakdown of what the buyer downloads. Mention exactly {prompt_count} ready-to-use "
         f"prompts, the topical categories covered, the PDF format, the [BRACKET] customisation placeholders, "
         f"and the Pro Tip line that accompanies every prompt. Use 6–8 bullets. Each bullet must be a complete sentence."),
        ("Who This Is For",
         "Write 4–6 bullets describing the ideal buyer — their role, their goals, the situations where this pack helps. "
         "Make it feel like the buyer is being personally addressed. End with one bullet describing who this is NOT for."),
        ("How To Use It",
         "Write a numbered list of 5–6 short steps, from download to first result. "
         "Be concrete: where to paste the prompt, what to fill into [BRACKETS], how to iterate."),
        ("FAQ",
         "Write at least 3 (ideally 4) Q&A pairs covering the questions Etsy buyers actually ask. "
         "Format each as `**Q: ...**` on its own line, then `A: ...` on the next line, with a blank line between pairs. "
         "Cover at minimum: 'Will this work with ChatGPT, Claude, and Gemini?', "
         "'Do I need any technical skills?', 'What format is the file and how do I download it?', "
         "and 'Can I use these prompts for client / commercial work?'. Pick the 3–4 most relevant and answer them in full."),
        ("Closing CTA",
         "Write 3–5 sentences urging the buyer to add the pack to their cart. "
         "Reinforce that it's an instant digital download, no waiting. End with a confident one-line call to action."),
    ]

    HEADERS = {
        "Opening Hook":   None,
        "What's Included": "WHAT'S INCLUDED",
        "Who This Is For": "WHO THIS IS FOR",
        "How To Use It":   "HOW TO USE IT",
        "FAQ":             "FREQUENTLY ASKED QUESTIONS",
        "Closing CTA":     "GET INSTANT ACCESS",
    }

    parts = []
    for name, instruction in sections:
        body = _generate_section(client, name, instruction, context)
        words = len(body.split())
        log.info("Copywriter section generated | section=%s words=%d chars=%d",
                 name, words, len(body))
        head = HEADERS[name]
        parts.append(f"━━━ {head} ━━━\n\n{body}" if head else body)

    return "\n\n".join(parts).strip()


def _generate_title_tags_price(
    client, prompt_count: int, product_name: str, product_summary: str,
) -> tuple[str, str, str]:
    msg = client.messages.create(
        model=MODEL,
        max_tokens=600,
        system="You produce exactly the requested fields, nothing else.",
        messages=[{"role": "user", "content": (
            f"Product: {product_name}\n"
            f"Prompt count: {prompt_count}\n\n"
            f"Details:\n{product_summary[:2500]}\n\n"
            f"Output exactly three lines, no extras, in this order:\n"
            f"TITLE: <Etsy listing title under 140 chars. It MUST start with the number {prompt_count} "
            f"(e.g. '{prompt_count} AI Prompts for ...'). Never use '50+' or any other count.>\n"
            f"TAGS: <exactly 13 comma-separated keywords, each under 20 chars>\n"
            f"PRICE: <USD price between 4.99 and 19.99, e.g. 9.99>"
        )}],
    )
    text = msg.content[0].text.strip()
    title = re.search(r'^TITLE:\s*(.+)$', text, re.MULTILINE)
    tags  = re.search(r'^TAGS:\s*(.+)$',  text, re.MULTILINE)
    price = re.search(r'^PRICE:\s*(.+)$', text, re.MULTILINE)

    title_str = title.group(1).strip() if title else f"{prompt_count} {product_name}"
    # Defensively force the count into the title regardless of LLM output.
    if not re.match(rf'^\s*{prompt_count}\b', title_str):
        stripped = re.sub(r'^\s*\d+\s*\+?\s*', '', title_str).strip()
        title_str = f"{prompt_count} {stripped}"
    title_str = title_str[:140]

    return (
        title_str,
        tags.group(1).strip() if tags else "",
        price.group(1).strip() if price else "9.99",
    )


# ── Entry point ───────────────────────────────────────────────────────────────

def run_copywriter(
    product_a: str | None, feasibility_a: dict,
    product_b: str | None, feasibility_b: dict,
    client,
) -> tuple[str, str]:
    """Select the higher-scoring viable product and write one Etsy listing.
    The description is generated section-by-section so it can never truncate.
    Returns (listing_text, selected_track) where selected_track is "A" or "B".
    """
    score_a = feasibility_a.get("score", 0) if product_a else -1
    score_b = feasibility_b.get("score", 0) if product_b else -1

    if score_a >= score_b:
        selected_product, selected_track = product_a, "A"
    else:
        selected_product, selected_track = product_b, "B"

    log.info("Copywriter selected track=%s score_a=%s score_b=%s",
             selected_track, score_a, score_b)

    selected_product = selected_product or ""
    prompt_count = _count_prompts(selected_product)
    product_name = _extract_product_name(selected_product)

    # Strip any leading "#" left over from a markdown heading.
    product_name = product_name.lstrip("#").strip()

    # Make sure the displayed product name agrees with the actual count.
    if prompt_count > 0:
        stripped = re.sub(r'^\s*\d+\s*\+?\s*', '', product_name).strip() or "AI Prompts"
        if not re.match(rf'^\s*{prompt_count}\b', stripped):
            product_name = f"{prompt_count} {stripped}"
        else:
            product_name = stripped

    log.info("Copywriter input | track=%s prompt_count=%d product_name=%s",
             selected_track, prompt_count, product_name)

    title, tags, price = _generate_title_tags_price(
        client, prompt_count, product_name, selected_product,
    )
    description = _build_description(
        client, prompt_count, product_name, selected_product,
    )

    word_count = len(description.split())
    char_count = len(description)
    log.info("Copywriter description complete | words=%d chars=%d title=%r",
             word_count, char_count, title)
    if word_count < 500:
        log.warning("Copywriter description below 500-word target | words=%d", word_count)

    listing = (
        f"TITLE: {title}\n\n"
        f"DESCRIPTION:\n{description}\n\n"
        f"TAGS: {tags}\n\n"
        f"PRICE: {price}"
    )
    return listing, selected_track
