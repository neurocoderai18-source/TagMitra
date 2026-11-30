"""
Ghost Toll — OCR Handler (Textract)
Receives a base64-encoded image of a Fastag bank statement or SMS screenshot.
Uses AWS Textract to extract text, then parses toll transaction patterns.
"""

import json
import base64
import re
import boto3
import os

textract = boto3.client("textract", region_name=os.environ.get("AWS_REGION", "ap-south-1"))


def cors_response(status, body):
    return {
        "statusCode": status,
        "headers": {
            "Content-Type": "application/json",
            "Access-Control-Allow-Origin": "*",
            "Access-Control-Allow-Headers": "Content-Type,X-Amz-Date,Authorization,X-Api-Key",
            "Access-Control-Allow-Methods": "POST,OPTIONS"
        },
        "body": json.dumps(body, default=str)
    }


def extract_text_from_image(image_bytes):
    """Call Textract DetectDocumentText on raw image bytes."""
    response = textract.detect_document_text(
        Document={"Bytes": image_bytes}
    )
    lines = []
    for block in response.get("Blocks", []):
        if block["BlockType"] == "LINE":
            lines.append(block["Text"])
    return lines


def parse_toll_transactions(lines):
    """
    Parse extracted text lines into structured toll transactions.
    
    Looks for patterns like:
    - "Toll: Kherki Daula | ₹155 | 15-Jul-2026 08:30"
    - "NETC Toll Debit ₹125.00 at Shahjahanpur on 2026-07-15 09:14"
    - "FASTag: Rs.85 debited at Gharaunda Toll 16-07-2026 16:45"
    - SMS format: "Rs 155.00 debited from FASTag ... Kherki Daula ... 15/07/2026 08:30:22"
    """
    transactions = []
    
    # Common amount patterns
    amount_patterns = [
        r'[₹Rs\.]+\s*([\d,]+\.?\d*)',
        r'([\d,]+\.?\d*)\s*(?:Rs|INR|₹)',
        r'debited.*?([\d,]+\.?\d*)',
        r'amount.*?([\d,]+\.?\d*)',
    ]
    
    # Common date patterns
    date_patterns = [
        r'(\d{4}-\d{2}-\d{2}[\sT]\d{2}:\d{2}(?::\d{2})?)',   # 2026-07-15 08:30:22
        r'(\d{2}/\d{2}/\d{4}\s+\d{2}:\d{2}(?::\d{2})?)',       # 15/07/2026 08:30:22
        r'(\d{2}-\w{3}-\d{4}\s+\d{2}:\d{2})',                   # 15-Jul-2026 08:30
        r'(\d{2}-\d{2}-\d{4}\s+\d{2}:\d{2}(?::\d{2})?)',       # 15-07-2026 08:30
    ]
    
    # Known toll plaza name keywords
    toll_keywords = [
        "toll", "plaza", "nhai", "netc", "fastag", "fasttag",
        "highway", "expressway", "debit", "debited"
    ]
    
    # Process lines - try to find transactions
    full_text = " | ".join(lines)
    
    # Strategy 1: Look for structured rows (table format in statements)
    for i, line in enumerate(lines):
        line_lower = line.lower()
        
        # Skip if no toll-related keyword
        has_keyword = any(kw in line_lower for kw in toll_keywords)
        # Also check adjacent lines
        if not has_keyword and i > 0:
            has_keyword = any(kw in lines[i-1].lower() for kw in toll_keywords)
        if not has_keyword and i < len(lines) - 1:
            has_keyword = any(kw in lines[i+1].lower() for kw in toll_keywords)
            
        if not has_keyword:
            continue
        
        # Try to extract amount
        amount = None
        for pattern in amount_patterns:
            m = re.search(pattern, line, re.IGNORECASE)
            if m:
                try:
                    amount = float(m.group(1).replace(",", ""))
                    if 10 <= amount <= 5000:  # Reasonable toll range
                        break
                    else:
                        amount = None
                except ValueError:
                    amount = None
        
        # Try to extract date/time (check current line + adjacent)
        timestamp = None
        search_text = line
        if i > 0:
            search_text = lines[i-1] + " " + search_text
        if i < len(lines) - 1:
            search_text = search_text + " " + lines[i+1]
            
        for pattern in date_patterns:
            m = re.search(pattern, search_text)
            if m:
                timestamp = m.group(1).strip()
                break
        
        # Extract plaza name (heuristic: remove amount, date, common words)
        plaza_name = line
        # Remove amount
        for pattern in amount_patterns:
            plaza_name = re.sub(pattern, "", plaza_name, flags=re.IGNORECASE)
        # Remove date
        for pattern in date_patterns:
            plaza_name = re.sub(pattern, "", plaza_name)
        # Remove common words
        for word in ["toll", "plaza", "nhai", "netc", "fastag", "debit", "debited",
                      "from", "your", "account", "rs", "inr", "₹", "|", "-", "at", "on"]:
            plaza_name = re.sub(r'\b' + word + r'\b', '', plaza_name, flags=re.IGNORECASE)
        plaza_name = re.sub(r'[^\w\s]', '', plaza_name).strip()
        plaza_name = re.sub(r'\s+', ' ', plaza_name).strip()
        
        if amount and timestamp and len(plaza_name) > 2:
            transactions.append({
                "plaza_name": plaza_name,
                "amount": amount,
                "timestamp": timestamp,
                "source_line": line,
            })
    
    return transactions


def lambda_handler(event, context):
    """Main handler: receive image, OCR it, parse transactions."""
    if event.get("httpMethod") == "OPTIONS":
        return cors_response(200, {"message": "OK"})
    
    try:
        body = json.loads(event.get("body", "{}"))
    except (json.JSONDecodeError, TypeError):
        return cors_response(400, {"error": "Invalid JSON body"})
    
    image_b64 = body.get("image")
    if not image_b64:
        return cors_response(400, {"error": "No image provided. Send base64-encoded image in 'image' field."})
    
    # Remove data URI prefix if present
    if "," in image_b64:
        image_b64 = image_b64.split(",", 1)[1]
    
    try:
        image_bytes = base64.b64decode(image_b64)
    except Exception:
        return cors_response(400, {"error": "Invalid base64 encoding"})
    
    # Size check (Textract limit: 5 MB for sync)
    if len(image_bytes) > 5 * 1024 * 1024:
        return cors_response(400, {"error": "Image too large. Maximum 5 MB."})
    
    # Call Textract
    try:
        lines = extract_text_from_image(image_bytes)
    except Exception as e:
        return cors_response(500, {"error": f"Textract failed: {str(e)}"})
    
    # Parse transactions from extracted text
    transactions = parse_toll_transactions(lines)
    
    return cors_response(200, {
        "raw_lines": lines,
        "transactions": transactions,
        "count": len(transactions),
    })
