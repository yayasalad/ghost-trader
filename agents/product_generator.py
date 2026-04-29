import json
import logging
import os
import re

log = logging.getLogger(__name__)


# ── Block builders ────────────────────────────────────────────────────────────

def _rich_text(text: str) -> list:
    return [{"type": "text", "text": {"content": str(text)[:2000]}}]

def _divider() -> dict:
    return {"object": "block", "type": "divider", "divider": {}}

def _heading(text: str, level: int = 2) -> dict:
    kind = f"heading_{level}"
    return {"object": "block", "type": kind, kind: {"rich_text": _rich_text(text)}}

def _paragraph(text: str) -> dict:
    return {"object": "block", "type": "paragraph",
            "paragraph": {"rich_text": _rich_text(text)}}

def _bullet(text: str) -> dict:
    return {"object": "block", "type": "bulleted_list_item",
            "bulleted_list_item": {"rich_text": _rich_text(text)}}

def _numbered(text: str) -> dict:
    return {"object": "block", "type": "numbered_list_item",
            "numbered_list_item": {"rich_text": _rich_text(text)}}

def _callout(text: str, emoji: str = "💡") -> dict:
    return {
        "object": "block", "type": "callout",
        "callout": {
            "rich_text": _rich_text(text),
            "icon": {"type": "emoji", "emoji": emoji},
        },
    }

def _toggle(text: str, children: list) -> dict:
    return {
        "object": "block", "type": "toggle",
        "toggle": {"rich_text": _rich_text(text), "children": children[:100]},
    }


# ── Property schema / value helpers ──────────────────────────────────────────

_VALID_COLORS = {
    "default", "gray", "brown", "orange", "yellow",
    "green", "blue", "purple", "pink", "red",
}

def _safe_color(c: str) -> str:
    return c if c in _VALID_COLORS else "default"

def _prop_schema(prop: dict) -> dict:
    t = prop["type"]
    if t == "title":       return {"title": {}}
    if t == "rich_text":   return {"rich_text": {}}
    if t == "date":        return {"date": {}}
    if t == "number":      return {"number": {"format": prop.get("format", "number")}}
    if t == "url":         return {"url": {}}
    if t == "email":       return {"email": {}}
    if t == "checkbox":    return {"checkbox": {}}
    if t in ("select", "multi_select"):
        opts = [{"name": o["name"], "color": _safe_color(o.get("color", "default"))}
                for o in prop.get("options", [])]
        return {t: {"options": opts}}
    return {"rich_text": {}}   # safe fallback

def _prop_value(value, ptype: str) -> dict | None:
    try:
        if ptype == "title":
            return {"title": [{"text": {"content": str(value)[:2000]}}]}
        if ptype == "rich_text":
            return {"rich_text": [{"text": {"content": str(value)[:2000]}}]}
        if ptype == "select":
            return {"select": {"name": str(value)}}
        if ptype == "multi_select":
            items = value if isinstance(value, list) else [value]
            return {"multi_select": [{"name": str(i)} for i in items]}
        if ptype == "date":
            return {"date": {"start": str(value)}}
        if ptype == "number":
            return {"number": float(value)}
        if ptype == "url":
            return {"url": str(value)}
        if ptype == "email":
            return {"email": str(value)}
        if ptype == "checkbox":
            return {"checkbox": bool(value)}
    except Exception:
        pass
    return None


# ── Step 1: Claude designs the full structure ─────────────────────────────────

def _design_product(market_research: str, client) -> dict:
    message = client.messages.create(
        model="claude-sonnet-4-20250514",
        max_tokens=4000,
        messages=[{"role": "user", "content":
            f"Design a premium Notion template based on this market research:\n\n{market_research}"}],
        system="""You are a premium Notion template designer for The Ghost Trader.
Design a high-quality, immediately useful Notion template to sell on Etsy.
Return ONLY valid JSON — no markdown fences, no explanation.

Required schema:
{
  "product_name": "string",
  "icon": "single emoji",
  "description": "one-sentence Etsy pitch",
  "hero_tagline": "inspiring 1-line subtitle shown at top of template",
  "how_to_use": ["step 1", "step 2", "step 3", "step 4"],
  "databases": [
    {
      "name": "database name",
      "icon": "single emoji",
      "description": "what this database tracks",
      "properties": [
        {"name": "Name", "type": "title"},
        {"name": "Status", "type": "select", "options": [
          {"name": "Not Started", "color": "red"},
          {"name": "In Progress", "color": "yellow"},
          {"name": "Done",        "color": "green"}
        ]},
        {"name": "Priority", "type": "select", "options": [
          {"name": "High",   "color": "red"},
          {"name": "Medium", "color": "yellow"},
          {"name": "Low",    "color": "blue"}
        ]},
        {"name": "Due Date", "type": "date"},
        {"name": "Tags", "type": "multi_select", "options": [
          {"name": "Tag A", "color": "blue"},
          {"name": "Tag B", "color": "green"},
          {"name": "Tag C", "color": "purple"}
        ]},
        {"name": "Notes",    "type": "rich_text"},
        {"name": "Complete", "type": "checkbox"}
      ],
      "sample_rows": [
        {"Name": "realistic row 1", "Status": "In Progress", "Priority": "High",   "Due Date": "2026-05-01", "Tags": ["Tag A"],         "Notes": "sample note", "Complete": false},
        {"Name": "realistic row 2", "Status": "Not Started", "Priority": "Medium", "Due Date": "2026-05-10", "Tags": ["Tag B"],         "Notes": "sample note", "Complete": false},
        {"Name": "realistic row 3", "Status": "Done",        "Priority": "Low",    "Due Date": "2026-04-20", "Tags": ["Tag A", "Tag C"],"Notes": "completed",   "Complete": true},
        {"Name": "realistic row 4", "Status": "In Progress", "Priority": "High",   "Due Date": "2026-05-05", "Tags": ["Tag C"],         "Notes": "ongoing",     "Complete": false},
        {"Name": "realistic row 5", "Status": "Not Started", "Priority": "Medium", "Due Date": "2026-05-15", "Tags": ["Tag B"],         "Notes": "planned",     "Complete": false}
      ]
    }
  ],
  "supporting_pages": [
    {
      "title": "🚀 Getting Started Guide",
      "icon": "🚀",
      "sections": [
        {
          "heading": "Welcome",
          "paragraphs": ["Welcome paragraph about template purpose."],
          "bullets": ["Key benefit 1", "Key benefit 2", "Key benefit 3"],
          "callout": {"emoji": "💡", "text": "Pro tip for new users"}
        },
        {
          "heading": "Setup Instructions",
          "paragraphs": ["How to set up in 3 steps."],
          "bullets": ["Step 1: duplicate the template", "Step 2: customize properties", "Step 3: add your data"],
          "callout": null
        }
      ]
    },
    {
      "title": "✨ Tips & Best Practices",
      "icon": "✨",
      "sections": [
        {
          "heading": "Power User Tips",
          "paragraphs": ["Get the most from this template."],
          "bullets": ["Tip 1", "Tip 2", "Tip 3", "Tip 4"],
          "callout": {"emoji": "🔥", "text": "Advanced tip for experienced users"}
        }
      ]
    }
  ]
}

Rules:
- Choose 1-2 databases that genuinely fit the product type.
- Replace all placeholder property names, tags, and sample data with domain-specific, realistic values.
- sample_rows must use ONLY option names you defined in that property's options list.
- Keep tags as short readable labels (max 20 chars each).
""",
    )
    raw = message.content[0].text.strip()
    raw = re.sub(r"^```(?:json)?\s*", "", raw, flags=re.MULTILINE)
    raw = re.sub(r"\s*```$", "", raw, flags=re.MULTILINE)
    return json.loads(raw)


# ── Step 2: Build Notion pages ────────────────────────────────────────────────

def _create_main_page(structure: dict, parent_page_id: str, notion) -> str:
    blocks = [
        _callout(structure["hero_tagline"], structure["icon"]),
        _divider(),
        _heading("📋 How to Use This Template", level=2),
        *[_numbered(step) for step in structure["how_to_use"]],
        _divider(),
        _heading("📦 What's Inside", level=2),
        *[_bullet(f"{db['icon']}  {db['name']} — {db['description']}")
          for db in structure.get("databases", [])],
        _divider(),
    ]
    page = notion.pages.create(
        parent={"type": "page_id", "page_id": parent_page_id},
        icon={"type": "emoji", "emoji": structure["icon"]},
        properties={"title": {"title": _rich_text(structure["product_name"])}},
        children=blocks[:100],
    )
    log.info("Created main page | name=%s id=%s", structure["product_name"], page["id"])
    return page["id"]


def _create_database(db: dict, parent_id: str, notion) -> str:
    # Build schema — ensure exactly one title property exists
    schema = {}
    has_title = False
    for prop in db["properties"]:
        schema[prop["name"]] = _prop_schema(prop)
        if prop["type"] == "title":
            has_title = True
    if not has_title:
        schema["Name"] = {"title": {}}

    prop_type_map = {p["name"]: p["type"] for p in db["properties"]}

    database = notion.databases.create(
        parent={"type": "page_id", "page_id": parent_id},
        icon={"type": "emoji", "emoji": db.get("icon", "📊")},
        title=_rich_text(db["name"]),
        properties=schema,
    )
    db_id = database["id"]
    log.info("Created database | name=%s id=%s", db["name"], db_id)

    # Add sample rows
    for row in db.get("sample_rows", [])[:5]:
        row_props = {}
        for col, val in row.items():
            ptype = prop_type_map.get(col, "rich_text")
            encoded = _prop_value(val, ptype)
            if encoded is not None:
                row_props[col] = encoded
        try:
            notion.pages.create(
                parent={"type": "database_id", "database_id": db_id},
                properties=row_props,
            )
        except Exception:
            log.warning("Skipped sample row | db=%s name=%s", db["name"], row.get("Name"))

    return db_id


def _create_supporting_page(page_def: dict, parent_id: str, notion):
    blocks = []
    for section in page_def.get("sections", []):
        blocks.append(_heading(section["heading"], level=2))
        for para in section.get("paragraphs", []):
            blocks.append(_paragraph(para))
        for b in section.get("bullets", []):
            blocks.append(_bullet(b))
        if section.get("callout"):
            c = section["callout"]
            blocks.append(_callout(c["text"], c.get("emoji", "💡")))
        blocks.append(_divider())

    notion.pages.create(
        parent={"type": "page_id", "page_id": parent_id},
        icon={"type": "emoji", "emoji": page_def.get("icon", "📄")},
        properties={"title": {"title": _rich_text(page_def["title"])}},
        children=blocks[:100],
    )
    log.info("Created supporting page | title=%s", page_def["title"])


def _create_notion_template(structure: dict, notion) -> str:
    parent_page_id = os.getenv("NOTION_PARENT_PAGE_ID", "").strip()
    if not parent_page_id:
        raise RuntimeError("NOTION_PARENT_PAGE_ID not set")

    main_id = _create_main_page(structure, parent_page_id, notion)

    for db in structure.get("databases", []):
        _create_database(db, main_id, notion)

    for page_def in structure.get("supporting_pages", []):
        _create_supporting_page(page_def, main_id, notion)

    url = f"https://notion.so/{main_id.replace('-', '')}"
    log.info("Template complete | name=%s url=%s", structure["product_name"], url)
    return url


# ── Fallback (Notion API unavailable) ────────────────────────────────────────

def _text_fallback(structure: dict) -> str:
    lines = [
        f"Product: {structure.get('product_name', 'Unknown')}",
        f"Description: {structure.get('description', '')}",
        "",
        "Databases:",
        *[f"  • {db['icon']} {db['name']}: {db.get('description', '')}"
          for db in structure.get("databases", [])],
        "",
        "Supporting pages:",
        *[f"  • {p['title']}" for p in structure.get("supporting_pages", [])],
    ]
    return "\n".join(lines)


# ── Public entry point ────────────────────────────────────────────────────────

def run_product_generator(market_research: str, client) -> str:
    structure = _design_product(market_research, client)
    log.info("Product designed | name=%s databases=%d supporting_pages=%d",
             structure.get("product_name"),
             len(structure.get("databases", [])),
             len(structure.get("supporting_pages", [])))

    try:
        from notion_client import Client as NotionClient
        notion = NotionClient(auth=os.getenv("NOTION_API_KEY"))
        url = _create_notion_template(structure, notion)
        db_names  = ", ".join(db["name"] for db in structure.get("databases", []))
        pg_names  = ", ".join(p["title"]  for p in structure.get("supporting_pages", []))
        return (
            f"Product: {structure['product_name']}\n"
            f"Description: {structure['description']}\n"
            f"Databases: {db_names}\n"
            f"Pages: {pg_names}\n"
            f"Notion URL: {url}"
        )
    except Exception:
        log.exception("Notion build failed — text fallback | name=%s",
                      structure.get("product_name"))
        return _text_fallback(structure)
