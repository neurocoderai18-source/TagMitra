"""Textract line parser used by the authenticated historical-audit endpoint."""
import base64
import re


def document_bytes(value):
    if not isinstance(value, str):
        raise ValueError("Choose a statement image.")
    if "," in value:
        value = value.split(",", 1)[1]
    try:
        raw = base64.b64decode(value, validate=True)
    except (ValueError, TypeError):
        raise ValueError("The statement image could not be decoded.") from None
    if not 100 <= len(raw) <= 5 * 1024 * 1024:
        raise ValueError("Use a PNG, JPEG or single-page PDF statement under 5 MB.")
    if raw.startswith(b"%PDF-"):
        return raw, "application/pdf", "pdf"
    if raw.startswith(b"\x89PNG\r\n\x1a\n"):
        return raw, "image/png", "png"
    if raw[:3] == b"\xff\xd8\xff":
        return raw, "image/jpeg", "jpg"
    raise ValueError("Use a PNG, JPEG or PDF statement file.")


def parse_lines(lines):
    """Extract conservative candidate rows; the owner confirms them before audit."""
    rows = []
    amount = re.compile(r"(?:₹|Rs\.?|INR)\s*([\d,]+(?:\.\d{1,2})?)", re.I)
    timestamp = re.compile(r"(\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2}(?::\d{2})?)")
    for index, line in enumerate(lines, 1):
        if not isinstance(line, str) or not re.search(r"toll|fastag|netc|debit", line, re.I):
            continue
        value, moment = amount.search(line), timestamp.search(line)
        if not value or not moment:
            continue
        cleaned = amount.sub("", line)
        cleaned = timestamp.sub("", cleaned)
        cleaned = re.sub(r"\b(toll|plaza|fastag|netc|debit(?:ed)?|from|at|on|rs|inr)\b", "", cleaned, flags=re.I)
        cleaned = re.sub(r"[^\w\s]", " ", cleaned)
        name = re.sub(r"\s+", " ", cleaned).strip()
        if len(name) < 3:
            continue
        rows.append({"transaction_id": "OCR-" + str(index), "plazaName": name,
                     "amount": value.group(1).replace(",", ""), "timestamp": moment.group(1) + "+05:30",
                     "source": "textract"})
    return rows


def extract(textract, document):
    response = textract.detect_document_text(Document=document)
    lines = [block["Text"] for block in response.get("Blocks", []) if block.get("BlockType") == "LINE" and block.get("Text")]
    return {"transactions": parse_lines(lines), "lines": lines[:200]}
