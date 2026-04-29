import base64
import logging
import os
import re

import requests

log = logging.getLogger(__name__)

# All deployment-specific values are read from the environment. Defaults here
# are non-sensitive and safe to ship in a public repo.
RESEND_URL = "https://api.resend.com/emails"

# Soft cap on the description length included in the email. Most listings come
# in well under this; the cap exists only to keep pathological outputs from
# producing 50-page emails.
MAX_DESCRIPTION_WORDS = 1200


def _server_url() -> str:
    return os.getenv("SERVER_URL", "http://localhost:8000").rstrip("/")


def _history_url() -> str:
    return f"{_server_url()}/history/view"


def _from_email() -> str:
    return (os.getenv("FROM_EMAIL") or "").strip()


def _to_email() -> str:
    # TO_EMAIL is the public name; NOTIFY_EMAIL is kept as a backwards-compat
    # alias so existing deployments keep working without a config edit.
    return (os.getenv("TO_EMAIL") or os.getenv("NOTIFY_EMAIL") or "").strip()


def _encode_attachment(path: str) -> dict | None:
    try:
        with open(path, "rb") as f:
            encoded = base64.b64encode(f.read()).decode("utf-8")
        filename = os.path.basename(path)
        if filename.endswith(".pdf"):
            mime = "application/pdf"
        elif filename.endswith(".zip"):
            mime = "application/zip"
        else:
            mime = "image/jpeg"
        return {"content": encoded, "filename": filename, "type": mime}
    except Exception:
        log.warning("Could not encode attachment | path=%s", path, exc_info=True)
        return None


def _parse_listing(listing: str) -> dict:
    """Pull TITLE / DESCRIPTION / TAGS / PRICE out of the copywriter listing.

    Mirrors the parser used by main._parse_listing but kept self-contained here
    to avoid a circular import (main.py imports notifier).
    """
    if not listing:
        return {"title": "", "description": "", "tags": [], "price": ""}

    t = re.search(r'^TITLE:\s*(.+?)\s*$',                    listing, re.MULTILINE)
    d = re.search(r'^DESCRIPTION:\s*(.+?)(?=\n\nTAGS:|\Z)', listing, re.MULTILINE | re.DOTALL)
    g = re.search(r'^TAGS:\s*(.+?)\s*$',                     listing, re.MULTILINE)
    p = re.search(r'^PRICE:\s*(.+?)\s*$',                     listing, re.MULTILINE)

    tags_raw = g.group(1).strip() if g else ""
    return {
        "title":       t.group(1).strip() if t else "",
        "description": (d.group(1).strip() if d else "").strip(),
        "tags":        [s.strip() for s in tags_raw.split(",") if s.strip()],
        "price":       p.group(1).strip() if p else "",
    }


def _cap_words(text: str, max_words: int) -> tuple[str, bool]:
    """Return (text, was_capped). Splits on whitespace and rejoins to avoid
    cutting mid-word. Newlines are preserved by treating them as whitespace
    that gets collapsed only at the cap boundary."""
    if not text:
        return "", False
    parts = text.split()
    if len(parts) <= max_words:
        return text, False
    # Find the byte offset of the (max_words)-th token so we can slice while
    # keeping the original newlines/formatting intact up to that point.
    needed = max_words
    idx = 0
    in_token = False
    for i, ch in enumerate(text):
        if ch.isspace():
            if in_token:
                needed -= 1
                if needed == 0:
                    idx = i
                    break
            in_token = False
        else:
            in_token = True
    else:
        # Loop finished without breaking → cap is exactly the whole text.
        return text, False
    return text[:idx].rstrip() + "\n\n[…description truncated for email]", True


def send_notification(category: str, product_name: str, listing_preview: str, run_id: int,
                      file_path: str = "", cover_path: str = ""):
    """Send the daily review email.

    `listing_preview` is the full copywriter listing string (the parameter name
    is kept for backwards compatibility with existing callers in main.py /
    scheduler.py). The email body now uses the parsed full description rather
    than a hard-truncated preview.
    """
    api_key   = os.getenv("RESEND_API_KEY")
    from_addr = _from_email()
    to_addr   = _to_email()

    missing = [
        name for name, val in (
            ("RESEND_API_KEY", api_key),
            ("FROM_EMAIL",     from_addr),
            ("TO_EMAIL",       to_addr),
        ) if not val
    ]
    if missing:
        log.warning(
            "Email notification skipped — missing env vars: %s | run_id=%s",
            ", ".join(missing), run_id,
        )
        return

    parsed       = _parse_listing(listing_preview or "")
    title        = parsed["title"]        or product_name or "(untitled)"
    description  = parsed["description"]
    tags         = parsed["tags"]
    price        = parsed["price"]

    full_word_count = len(description.split()) if description else 0
    used_full       = bool(description)
    body_desc, was_capped = _cap_words(description, MAX_DESCRIPTION_WORDS)

    if not used_full:
        # No DESCRIPTION: section was found — fall back to the raw listing
        # text so the recipient still gets some context, but log loudly.
        body_desc = (listing_preview or "").strip()
        log.warning("Email description fallback in use | run_id=%s reason=no_description_section", run_id)

    body_word_count = len(body_desc.split())
    log.info(
        "Email body description | run_id=%s mode=%s full_words=%d body_words=%d capped=%s cap_words=%d",
        run_id,
        "full" if used_full else "fallback",
        full_word_count,
        body_word_count,
        was_capped,
        MAX_DESCRIPTION_WORDS,
    )

    tags_line  = ", ".join(tags) if tags else "(none)"
    price_line = f"${price}" if price else "(not set)"

    body = (
        "The Ghost Trader completed today's automated pipeline run.\n"
        "\n"
        f"Category:     {category}\n"
        f"Product:      {title}\n"
        f"Run ID:       {run_id}\n"
        f"Price:        {price_line}\n"
        f"Tags:         {tags_line}\n"
        "\n"
        "─── Full Description ───\n"
        "\n"
        f"{body_desc}\n"
        "\n"
        "─── View full results ───\n"
        f"{_history_url()}\n"
    )

    payload = {
        "from": from_addr,
        "to": [to_addr],
        "subject": "The Ghost Trader — Daily Product Ready for Review",
        "text": body,
    }

    attachments = []
    file_ok  = bool(file_path)  and os.path.isfile(file_path)
    cover_ok = bool(cover_path) and os.path.isfile(cover_path)
    log.info(
        "Notification attachment check | run_id=%s file_path=%r exists=%s cover_path=%r exists=%s",
        run_id, file_path, file_ok, cover_path, cover_ok,
    )
    if file_path and not file_ok:
        log.warning("Product file missing — skipping attachment | path=%s", file_path)
    if cover_path and not cover_ok:
        log.warning("Cover image missing — skipping attachment | path=%s", cover_path)

    if file_ok:
        att = _encode_attachment(file_path)
        if att:
            attachments.append(att)
            log.info("Attaching product file | file=%s bytes=%d",
                     os.path.basename(file_path), os.path.getsize(file_path))
    if cover_ok:
        att = _encode_attachment(cover_path)
        if att:
            attachments.append(att)
            log.info("Attaching cover image | file=%s bytes=%d",
                     os.path.basename(cover_path), os.path.getsize(cover_path))
    if attachments:
        payload["attachments"] = attachments
    else:
        log.warning("Notification has NO attachments | run_id=%s", run_id)

    try:
        response = requests.post(
            RESEND_URL,
            headers={"Authorization": f"Bearer {api_key}"},
            json=payload,
            timeout=30,
        )
        response.raise_for_status()
        log.info("Notification sent | run_id=%s to=%s body_chars=%d",
                 run_id, to_addr, len(body))
    except Exception:
        log.exception("Failed to send notification | run_id=%s", run_id)
