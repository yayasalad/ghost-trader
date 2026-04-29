import html as html_lib
import logging
import os
import re
from datetime import datetime

log = logging.getLogger(__name__)

OUTPUT_DIR    = os.getenv("OUTPUT_DIR", "outputs")
COMPETITOR_REF = os.path.join("references", "prompt_packs", "competitor_analysis.txt")


def _load_reference(path: str) -> str:
    try:
        with open(path, encoding="utf-8") as f:
            content = f.read()
        log.info("Reference loaded | path=%s chars=%d", path, len(content))
        return content
    except Exception:
        log.warning("Reference file not found | path=%s", path)
        return ""


# ── Helpers ───────────────────────────────────────────────────────────────────

def _slugify(name: str) -> str:
    s = re.sub(r'[^\w\s-]', '', name.lower().strip())
    s = re.sub(r'[\s_]+', '-', s)[:40].strip('-')
    return f"{s}-{datetime.now().strftime('%Y%m%d%H%M%S')}"


def _normalize_title(name: str, count: int) -> str:
    """Rewrite the product title so it begins with the actual prompt count.

    Strips any leading number/range like "50", "50+", "100-150" and prepends
    the real count. Never produces "50+" unless count is genuinely 50.
    """
    base = re.sub(r'^\s*\d+\s*[-–+]?\s*\d*\s*\+?\s*', '', name).strip()
    if not base:
        base = "AI Prompts"
    return f"{count} {base}"


def _derive_subject(product_name: str) -> str:
    """Pull the audience/topic out of a product name for the cover subtitle.
    e.g. '38 Data Science AI Prompts | Advanced Analytics' -> 'FOR DATA SCIENCE'.
    Returns '' if nothing meaningful is left.
    """
    s = re.sub(r'^\s*\d+\s*\+?\s*', '', product_name)
    s = re.split(r'[|–—]', s, maxsplit=1)[0]
    s = re.sub(r'\bAI\s+Prompts?\b', '', s, flags=re.IGNORECASE)
    s = re.sub(r'\bPrompts?\b', '', s, flags=re.IGNORECASE)
    s = re.sub(r'\s+', ' ', s).strip(" -|:")
    return f"FOR {s.upper()}" if s else ""


def _parse_markdown(text: str) -> dict:
    m = re.search(r'^#\s+(.+)$', text, re.MULTILINE)
    product_name = m.group(1).strip() if m else "Prompt Pack"

    m = re.search(r'\*\*Tagline:\*\*\s*(.+)', text)
    tagline = m.group(1).strip() if m else "Your AI Productivity Collection"

    # Everything after the first --- separator is category content
    parts = re.split(r'\n---+\n', text, maxsplit=1)
    cat_text = parts[1] if len(parts) > 1 else text

    _SKIP = {"what's included", "how to use these prompts"}
    categories = []
    for section in re.split(r'\n## ', cat_text):
        if not section.strip():
            continue
        lines = section.strip().split('\n')
        cat_name = lines[0].strip('# ').strip()
        if cat_name.lower() in _SKIP:
            continue

        prompts = []
        for block in re.split(r'\n###\s+', section)[1:]:
            blines = block.split('\n')
            title = re.sub(r'^Prompt\s+\d+:\s*', '', blines[0].strip())
            code_m = re.search(r'```[a-z]*\n?(.*?)\n?```', block, re.DOTALL)
            if code_m:
                prompt_text = code_m.group(1).strip()
                after = block[code_m.end():]
                tip_m = re.search(r'\*\*Pro Tip:\*\*\s*(.+?)(?:\n|$)', after)
                pro_tip = tip_m.group(1).strip() if tip_m else ""
            else:
                prompt_text = '\n'.join(blines[1:]).strip()[:600]
                pro_tip = ""
            if title and prompt_text:
                prompts.append({"title": title, "text": prompt_text, "pro_tip": pro_tip})

        if cat_name and prompts:
            categories.append({"name": cat_name, "prompts": prompts})

    return {"product_name": product_name, "tagline": tagline, "categories": categories}


# ── PDF builder ───────────────────────────────────────────────────────────────

def _build_pdf(parsed: dict, slug: str) -> str:
    from reportlab.lib.pagesizes import letter
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import inch
    from reportlab.lib.colors import HexColor, white
    from reportlab.lib.enums import TA_CENTER, TA_LEFT
    from reportlab.platypus import (
        SimpleDocTemplate, Paragraph, Spacer,
        PageBreak, Table, TableStyle, HRFlowable, KeepTogether,
    )

    os.makedirs(OUTPUT_DIR, exist_ok=True)
    path = os.path.join(OUTPUT_DIR, f"{slug}.pdf")

    W, H      = letter
    MARGIN    = 0.75 * inch
    CONTENT_W = W - 2 * MARGIN

    C_DARK   = HexColor('#1a1a2e')
    C_ACCENT = HexColor('#e94560')
    C_HEADER = HexColor('#16213e')
    C_BOX    = HexColor('#f4f4f4')
    C_BORDER = HexColor('#d9d9d9')
    C_TEXT   = HexColor('#2d2d2d')
    C_MUTED  = HexColor('#888888')

    product_name = parsed["product_name"]
    tagline      = parsed["tagline"]
    categories   = parsed["categories"]
    total_prompts = sum(len(c["prompts"]) for c in categories)

    # ── Styles ────────────────────────────────────────────────────────────────
    S = {
        "toc_h":    ParagraphStyle("toc_h",    fontName="Helvetica-Bold",    fontSize=18, textColor=C_DARK,   spaceAfter=14),
        "toc_row":  ParagraphStyle("toc_row",  fontName="Helvetica",          fontSize=11, textColor=C_TEXT,   spaceAfter=6, leftIndent=8),
        "cat_hdr":  ParagraphStyle("cat_hdr",  fontName="Helvetica-Bold",    fontSize=13, textColor=white,    alignment=TA_LEFT),
        "p_title":  ParagraphStyle("p_title",  fontName="Helvetica-Bold",    fontSize=11, textColor=C_DARK,   spaceAfter=5),
        "p_body":   ParagraphStyle("p_body",   fontName="Courier",            fontSize=9,  textColor=C_TEXT,   leading=13),
        "p_tip":    ParagraphStyle("p_tip",    fontName="Helvetica-Oblique",  fontSize=9,  textColor=HexColor('#555555'), spaceBefore=6),
    }

    # ── Page callbacks ────────────────────────────────────────────────────────
    def _cover(canvas, doc):
        canvas.saveState()
        # Solid dark background
        canvas.setFillColor(C_DARK)
        canvas.rect(0, 0, W, H, fill=1, stroke=0)
        # Top + bottom accent bars
        canvas.setFillColor(C_ACCENT)
        canvas.rect(0, H - 6, W, 6, fill=1, stroke=0)
        canvas.rect(0, 0,     W, 6, fill=1, stroke=0)

        # Top brand label
        canvas.setFont("Helvetica-Bold", 11)
        canvas.setFillColor(white)
        canvas.drawCentredString(W / 2, H * 0.86, "T H E   G H O S T   T R A D E R")
        canvas.setStrokeColor(C_ACCENT)
        canvas.setLineWidth(1)
        canvas.line(W * 0.35, H * 0.85, W * 0.65, H * 0.85)

        # Hero count number
        canvas.setFont("Helvetica-Bold", 220)
        canvas.setFillColor(white)
        canvas.drawCentredString(W / 2, H * 0.55, str(total_prompts))

        # "AI PROMPTS" label
        canvas.setFont("Helvetica-Bold", 32)
        canvas.setFillColor(C_ACCENT)
        canvas.drawCentredString(W / 2, H * 0.46, "AI PROMPTS")

        # Subject line (e.g. "FOR DATA SCIENCE")
        subject = _derive_subject(product_name)
        if subject:
            subject = subject if len(subject) <= 44 else subject[:42] + "…"
            canvas.setFont("Helvetica-Bold", 18)
            canvas.setFillColor(white)
            canvas.drawCentredString(W / 2, H * 0.41, subject)

        # Tagline
        tag = tagline if len(tagline) <= 78 else tagline[:76] + "…"
        canvas.setFont("Helvetica-Oblique", 11)
        canvas.setFillColor(HexColor('#bdb6d6'))
        canvas.drawCentredString(W / 2, H * 0.375, tag)

        # Divider
        canvas.setStrokeColor(C_ACCENT)
        canvas.setLineWidth(0.8)
        canvas.line(W * 0.30, H * 0.345, W * 0.70, H * 0.345)

        # Stats line — uses actual prompt count
        canvas.setFont("Helvetica", 11)
        canvas.setFillColor(C_MUTED)
        canvas.drawCentredString(
            W / 2, H * 0.32,
            f"{total_prompts} Prompts   •   {len(categories)} Categories   •   Instant Download",
        )

        # Bottom branding
        canvas.setFont("Helvetica-Bold", 10)
        canvas.setFillColor(C_ACCENT)
        canvas.drawCentredString(W / 2, MARGIN * 0.6, "THE GHOST TRADER")
        canvas.restoreState()

    def _page_footer(canvas, doc):
        canvas.saveState()
        canvas.setFont("Helvetica", 8)
        canvas.setFillColor(C_MUTED)
        short = product_name if len(product_name) <= 38 else product_name[:36] + "…"
        canvas.drawString(MARGIN, MARGIN * 0.42, f"The Ghost Trader  •  {short}")
        canvas.drawRightString(W - MARGIN, MARGIN * 0.42, f"Page {doc.page}")
        canvas.setStrokeColor(C_BORDER)
        canvas.setLineWidth(0.4)
        canvas.line(MARGIN, MARGIN * 0.6, W - MARGIN, MARGIN * 0.6)
        canvas.restoreState()

    # ── Story ─────────────────────────────────────────────────────────────────
    story = []

    # Cover page — tiny spacer anchors content on page 1, PageBreak moves to page 2
    # onFirstPage callback paints the full cover design on the canvas of page 1
    story.append(Spacer(1, 1))
    story.append(PageBreak())

    # Table of Contents
    story.append(Paragraph("Table of Contents", S["toc_h"]))
    story.append(HRFlowable(width=CONTENT_W, thickness=1, color=C_ACCENT, spaceAfter=10))
    for i, cat in enumerate(categories, 1):
        story.append(Paragraph(
            f"{i}.&nbsp;&nbsp;<b>{html_lib.escape(cat['name'])}</b>"
            f"<font color='#888888'>  ({len(cat['prompts'])} prompts)</font>",
            S["toc_row"],
        ))
    story.append(PageBreak())

    # Categories
    for cat in categories:
        # Colored section header
        hdr = Table(
            [[Paragraph(html_lib.escape(cat["name"]).upper(), S["cat_hdr"])]],
            colWidths=[CONTENT_W],
        )
        hdr.setStyle(TableStyle([
            ('BACKGROUND',    (0, 0), (-1, -1), C_HEADER),
            ('TOPPADDING',    (0, 0), (-1, -1), 10),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 10),
            ('LEFTPADDING',   (0, 0), (-1, -1), 14),
            ('RIGHTPADDING',  (0, 0), (-1, -1), 14),
        ]))
        story.append(hdr)
        story.append(Spacer(1, 8))

        for prompt in cat["prompts"]:
            cell = [
                Paragraph(html_lib.escape(prompt["title"]), S["p_title"]),
                Paragraph(html_lib.escape(prompt["text"]), S["p_body"]),
            ]
            if prompt.get("pro_tip"):
                cell.append(Paragraph(
                    f"<b>Pro Tip:</b> {html_lib.escape(prompt['pro_tip'])}",
                    S["p_tip"],
                ))
            box = Table([[cell]], colWidths=[CONTENT_W])
            box.setStyle(TableStyle([
                ('BACKGROUND',    (0, 0), (-1, -1), C_BOX),
                ('BOX',           (0, 0), (-1, -1), 0.5, C_BORDER),
                ('LINEBEFORE',    (0, 0), (0, -1),  3,   C_ACCENT),
                ('TOPPADDING',    (0, 0), (-1, -1), 11),
                ('BOTTOMPADDING', (0, 0), (-1, -1), 11),
                ('LEFTPADDING',   (0, 0), (-1, -1), 14),
                ('RIGHTPADDING',  (0, 0), (-1, -1), 14),
                ('VALIGN',        (0, 0), (-1, -1), 'TOP'),
            ]))
            story.append(KeepTogether([box, Spacer(1, 10)]))

        story.append(Spacer(1, 16))

    # Build
    doc = SimpleDocTemplate(
        path, pagesize=letter,
        topMargin=MARGIN, bottomMargin=MARGIN,
        leftMargin=MARGIN, rightMargin=MARGIN,
    )
    doc.build(story, onFirstPage=_cover, onLaterPages=_page_footer)
    log.info("PDF built | slug=%s categories=%d prompts=%d", slug, len(categories), total_prompts)
    return path


# ── Cover image ───────────────────────────────────────────────────────────────

def _build_cover_image(parsed: dict, slug: str, total_prompts: int) -> str:
    """Render a premium-looking PIL cover with the actual prompt count as hero."""
    from PIL import Image, ImageDraw, ImageFont

    W, H = 2000, 2500  # 4:5 portrait — Etsy gallery friendly

    # Smooth vertical gradient via a 1-pixel-wide column stretched to W (fast)
    top    = (12, 14, 38)    # deep navy
    bottom = (58, 22, 92)    # rich purple
    grad = Image.new("RGB", (1, H))
    gpx  = grad.load()
    for y in range(H):
        t = y / max(1, H - 1)
        gpx[0, y] = (
            int(top[0] + (bottom[0] - top[0]) * t),
            int(top[1] + (bottom[1] - top[1]) * t),
            int(top[2] + (bottom[2] - top[2]) * t),
        )
    img  = grad.resize((W, H), Image.BILINEAR).convert("RGB")
    draw = ImageDraw.Draw(img)

    accent = (240, 90, 130)
    white  = (255, 255, 255)
    muted  = (200, 192, 230)

    # Top + bottom accent bars
    bar_h = 14
    draw.rectangle([(0, 0),         (W, bar_h)], fill=accent)
    draw.rectangle([(0, H - bar_h), (W, H)],     fill=accent)

    try:
        f_brand  = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",  44)
        f_count  = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", 620)
        f_label  = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", 140)
        f_subj   = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",  78)
        f_tag    = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",       48)
        f_feat   = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",  46)
    except OSError:
        f_brand = f_count = f_label = f_subj = f_tag = f_feat = ImageFont.load_default()

    def text_size(text, font):
        b = draw.textbbox((0, 0), text, font=font)
        return b[2] - b[0], b[3] - b[1]

    def draw_centered(text, font, y, fill):
        tw, th = text_size(text, font)
        draw.text(((W - tw) // 2, y), text, font=font, fill=fill)
        return th

    def truncate(text, font, max_w):
        if text_size(text, font)[0] <= max_w:
            return text
        while text and text_size(text + "…", font)[0] > max_w:
            text = text[:-1]
        return (text + "…") if text else ""

    def wrap_lines(text, font, max_w, max_lines=2):
        words = text.split()
        lines, cur = [], ""
        for w in words:
            cand = (cur + " " + w).strip()
            if text_size(cand, font)[0] <= max_w:
                cur = cand
            else:
                if cur:
                    lines.append(cur)
                cur = w
            if len(lines) == max_lines - 1 and text_size(cur, font)[0] > max_w:
                cur = truncate(cur, font, max_w)
        if cur:
            lines.append(cur)
        if len(lines) > max_lines:
            lines = lines[:max_lines]
            lines[-1] = truncate(lines[-1] + "…", font, max_w)
        return lines

    product_name = parsed["product_name"]
    tagline      = parsed["tagline"]
    categories   = parsed["categories"]

    inner_w = W - 240  # 120px side padding for typography

    # Brand banner at top
    brand = "THE  GHOST  TRADER"
    brand_y = 150
    draw_centered(brand, f_brand, brand_y, white)
    bw, bh = text_size(brand, f_brand)
    bx = (W - bw) // 2
    draw.line([(bx, brand_y + bh + 24), (bx + bw, brand_y + bh + 24)], fill=accent, width=4)

    # Hero count number
    count_text = str(total_prompts)
    cw, ch     = text_size(count_text, f_count)
    count_y    = 420
    draw.text(((W - cw) // 2, count_y), count_text, font=f_count, fill=white)

    # "AI PROMPTS" label, well clear of the count's descender area
    label    = "AI PROMPTS"
    label_y  = count_y + ch + 110
    label_h  = draw_centered(label, f_label, label_y, accent)

    # Subject line ("FOR DATA SCIENCE")
    subject = _derive_subject(product_name)
    cursor_y = label_y + label_h + 70
    if subject:
        subj = truncate(subject, f_subj, inner_w)
        sh   = draw_centered(subj, f_subj, cursor_y, white)
        cursor_y += sh + 60

    # Tagline (wrap up to 2 lines)
    for line in wrap_lines(tagline, f_tag, inner_w, max_lines=2):
        th = draw_centered(line, f_tag, cursor_y, muted)
        cursor_y += th + 18

    # Feature row near the bottom (kept short to fit comfortably)
    features  = [
        f"{total_prompts} Prompts",
        f"{len(categories)} Categories",
        "Instant Download",
    ]
    feat_text = "   •   ".join(features)
    feat_text = truncate(feat_text, f_feat, inner_w)
    draw_centered(feat_text, f_feat, H - 330, white)

    # Footer brand
    footer = "THE GHOST TRADER"
    draw_centered(footer, f_brand, H - 180, accent)

    cover_path = os.path.join(OUTPUT_DIR, f"{slug}_cover.jpg")
    img.save(cover_path, "JPEG", quality=92)
    log.info("Cover image saved | path=%s prompts=%d size=%dx%d", cover_path, total_prompts, W, H)
    return cover_path


# ── Entry point ───────────────────────────────────────────────────────────────

def run_prompt_pack_generator(best_opportunity: str, client) -> str:
    log.info("Prompt pack generator | opportunity=%s", best_opportunity[:80])

    competitor_insights = _load_reference(COMPETITOR_REF)
    insights_block = (
        f"\n\n=== COMPETITOR INTELLIGENCE ===\n{competitor_insights}\n=== END INTELLIGENCE ==="
        if competitor_insights else ""
    )

    system_prompt = f"""You are the Prompt Pack Generator for The Ghost Trader.
        Create a polished, immediately usable prompt pack to sell on Etsy.{insights_block}

        CRITICAL REQUIREMENT: You MUST generate exactly 50 prompts minimum. Do not stop early.
        Complete all 5 categories with 10 prompts each. Stopping before 50 prompts is a failure.

        Based on the competitor insights above, follow these winning patterns:
        - Target ONE specific niche audience (not everyone)
        - Each prompt must include [BRACKET] placeholders for customisation
        - Every prompt must end with a **Pro Tip:** line showing how to get better results
        - Use role-playing openers ("Act as a [expert role]...")
        - Focus on BUSINESS OUTCOMES, not abstract concepts
        - Generate exactly 5 categories with exactly 10 prompts each (50 total)

        Structure your output exactly as:
        # [Product Name — follow the winning title formula: "[Specific Audience] AI Prompts | [Benefit]". Do NOT include any numeric count or "50+" in the title; the system injects the actual prompt count automatically.]
        **Tagline:** one sentence pitch targeting the specific audience

        ## What's Included
        - Brief overview of the pack

        ## How to Use These Prompts
        - 3 short numbered instructions

        ---

        ## [Category Name]
        ### Prompt 1: [Descriptive Title]
        ```
        [Full prompt text using "Act as a [role]..." format with [BRACKET] placeholders]
        ```
        **Pro Tip:** [One sentence on how to get even better results from this prompt]

        ### Prompt 2: [Descriptive Title]
        ```
        [Full prompt text]
        ```
        **Pro Tip:** [One sentence tip]

        [Continue through Prompt 10 — you MUST reach Prompt 10 in every category]

        ---

        Rules:
        - You MUST write all 5 categories and all 10 prompts in each — do not truncate or summarise
        - Every single prompt must have a **Pro Tip:** line immediately after its code block
        - Every prompt must contain at least one [BRACKET] for customisation
        - Prompts must be complete and copy-paste ready — no vague instructions
        - Make prompts specific, detailed, and solve ONE concrete problem each"""

    message = client.messages.create(
        model="claude-sonnet-4-20250514",
        max_tokens=8000,
        messages=[{"role": "user", "content":
            f"Create a complete, sellable prompt pack for this opportunity:\n\n{best_opportunity}"}],
        system=system_prompt,
    )
    text = message.content[0].text

    try:
        parsed = _parse_markdown(text)
        total_prompts = sum(len(c["prompts"]) for c in parsed["categories"])

        # Force the title to start with the actual count, regardless of what the LLM wrote.
        parsed["product_name"] = _normalize_title(parsed["product_name"], total_prompts)

        # Rewrite the markdown # heading so the count is consistent in the
        # text returned to downstream agents (copywriter, notifier).
        text = re.sub(
            r'^#\s+.+$',
            f"# {parsed['product_name']}",
            text, count=1, flags=re.MULTILINE,
        )
        log.info("Product title normalised | name=%s prompts=%d categories=%d",
                 parsed["product_name"], total_prompts, len(parsed["categories"]))

        slug = _slugify(parsed["product_name"])
        pdf_path = _build_pdf(parsed, slug)
        filename = os.path.basename(pdf_path)
        log.info("PDF ready | file=%s", filename)

        cover_path = ""
        try:
            cover_path = _build_cover_image(parsed, slug, total_prompts)
            log.info("Cover image built | path=%s exists=%s", cover_path, os.path.isfile(cover_path))
        except Exception:
            log.exception("Cover image generation failed")

        result = (
            f"{text}\n\n"
            f"download_url: /download/{filename}\n"
            f"file_path: {pdf_path}\n"
            f"prompt_count: {total_prompts}\n"
            f"product_name: {parsed['product_name']}"
        )
        if cover_path:
            result += f"\ncover_path: {cover_path}"
        log.info("Product output trailer | download_url=/download/%s file_path=%s cover_path=%s prompt_count=%d",
                 filename, pdf_path, cover_path, total_prompts)
        return result
    except Exception:
        log.exception("PDF generation failed — returning text only")
        return text
