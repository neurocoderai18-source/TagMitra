"""Tiny HTTPS console host for accounts where Amplify is unavailable.

The Lambda Function URL is deliberately only responsible for immutable public
console files. All vehicle, GPS, and statement data remains behind the API
Gateway JWT authorizer and DynamoDB.
"""
import base64
import io
import json
import mimetypes
import os
import zipfile


FILES = {}
with zipfile.ZipFile(io.BytesIO(base64.b64decode(WEB_BUNDLE))) as bundle:
    for name in bundle.namelist():
        FILES[name] = bundle.read(name)


def handler(event, context):
    path = (event.get("rawPath") or "/").lstrip("/") or "index.html"
    if path == "config.js":
        body = "window.GHOST_API=" + json.dumps(os.environ["API_URL"]) + ";"
        mime = "application/javascript; charset=utf-8"
    elif path in FILES:
        body = FILES[path].decode("utf-8")
        mime = mimetypes.guess_type(path)[0] or "application/octet-stream"
        if mime.startswith("text/") or mime in ("application/javascript", "application/json"):
            mime += "; charset=utf-8"
    else:
        return {"statusCode": 404, "headers": {"content-type": "text/plain; charset=utf-8"}, "body": "Not found"}
    return {
        "statusCode": 200,
        "headers": {
            "content-type": mime,
            "cache-control": "no-store" if path == "config.js" else "public, max-age=300",
            "x-content-type-options": "nosniff",
            "referrer-policy": "no-referrer",
            "permissions-policy": "geolocation=(self), camera=(), microphone=()",
            "content-security-policy": "default-src 'self'; script-src 'self'; style-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'; connect-src 'self' https://*.execute-api.*.amazonaws.com https://*.auth.*.amazoncognito.com",
        },
        "body": body,
    }
