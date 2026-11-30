"""TagMitra EC2 application server.

Runs the website, private account API, reconciliation worker, scheduled S3
importer and optional AWS integrations without Lambda or API Gateway. Nginx
binds the public origin; this process listens only on loopback.

Updated to serve the full production frontend with all pages.
"""
import base64
import csv
import hashlib
import io
import json
import mimetypes
import os
import queue
import secrets
import threading
import time
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import boto3

from api import dispatch
from evidence import ident, normalize
from local_login import authenticate, session
from ocr import document_bytes, extract
from service import now, reconcile, start_demo
from storage import CloudStore, LocalStore, pack

ROOT = Path(__file__).resolve().parents[1]
STATIC = ROOT / "console"
if os.getenv("TABLE"):
    store = CloudStore()
else:
    state = Path(os.getenv("TAGMITRA_STATE", ROOT / ".local"))
    state.mkdir(parents=True, exist_ok=True)
    store = LocalStore(state / "ec2.sqlite")

jobs = queue.Queue()
auth_attempts = {}

# Files the new frontend needs
STATIC_FILES = {
    "index.html", "tagmitra.css", "tagmitra-app.js", "config.js",
    # Legacy files kept for backward compatibility
    "desk.js", "journey.js", "audit.js", "desk.css", "browser-audit.js",
}


def enqueue(fleet, events, delay=0):
    """Put accepted evidence on the in-process worker queue."""
    message = (fleet, events, now())
    if delay:
        timer = threading.Timer(delay, lambda: jobs.put(message))
        timer.daemon = True
        timer.start()
    else:
        jobs.put(message)


def send_alert(fleet, case):
    sender = os.getenv("SENDER", "").strip()
    if not sender or fleet.startswith("demo/"):
        return
    email = (store.get(fleet, "alerts") or {}).get("email")
    if not email:
        return
    duplicate = case["status"] == "duplicate_review"
    marker = "possible-duplicate" if duplicate else case.get("flagged", "review")
    key = "mail/" + case["id"] + "/" + marker
    if not store.put(fleet, key, {"state": "reserved"}, once=True):
        return
    text = ("Two FASTag debits may be duplicates." if duplicate else
            "TagMitra identified FASTag transaction " + marker + " for review.")
    text += " Sign in to inspect the evidence before contacting your issuer."
    try:
        boto3.client("ses").send_email(
            Source=sender, Destination={"ToAddresses": [email]},
            Message={"Subject": {"Data": "TagMitra | Charge needs review"},
                     "Body": {"Text": {"Data": text}}})
        store.put(fleet, key, {"state": "accepted", "at": now()})
    except Exception as exc:
        store.put(fleet, key, {"state": "unconfirmed", "at": now()})
        print("email_unconfirmed", type(exc).__name__, flush=True)


def worker():
    while True:
        fleet, events, received = jobs.get()
        try:
            for event in events:
                reconcile(store, fleet, event, received, send_alert)
        except Exception as exc:
            print("worker_error", type(exc).__name__, flush=True)
        finally:
            jobs.task_done()


def private_sample(claims):
    account = claims.get("sub") if claims.get("token_use") == "id" else None
    if not account:
        raise PermissionError("Sign in before loading provider activity.")
    fleet = "operator/" + ident(account)
    profiles = store.rows(fleet, "profile/")
    if not profiles:
        raise ValueError("Add a vehicle before loading provider activity.")
    vehicle = profiles[0]["vehicle"]
    run = secrets.token_hex(5)
    base = datetime.now(timezone.utc) - timedelta(minutes=4)
    tolls = [
        normalize(dict(kind="toll", id="SAMPLE-" + run + "-A", vehicle=vehicle,
                       plaza="540003", paise=19000,
                       time=base.isoformat(timespec="milliseconds"))),
        normalize(dict(kind="toll", id="SAMPLE-" + run + "-B", vehicle=vehicle,
                       plaza="540005", paise=17500,
                       time=(base + timedelta(minutes=4)).isoformat(timespec="milliseconds"))),
    ]
    tracker = normalize(dict(kind="gps", id="SAMPLE-" + run + "-GPS", vehicle=vehicle,
                             lat=18.8011, lon=73.2854, accuracy=12,
                             time=(base + timedelta(seconds=10)).isoformat(timespec="milliseconds")))
    tracker["source"] = "tracker"
    enqueue(fleet, tolls)
    enqueue(fleet, [tracker], delay=6)
    return {"run": run, "vehicle": vehicle}


def sync_s3_feeds():
    """Import authorised CSV/JSON exports placed in the private S3 bucket."""
    bucket = os.getenv("INBOX", "")
    if not bucket:
        return {"accepted": 0, "rejected": 0}
    s3 = boto3.client("s3")
    accepted = rejected = 0
    for page in s3.get_paginator("list_objects_v2").paginate(Bucket=bucket, Prefix="feeds/"):
        for obj in page.get("Contents", []):
            key = obj["Key"]
            parts = key.split("/")
            if len(parts) != 3 or not key.endswith((".json", ".csv")):
                continue
            version = hashlib.sha256((key + obj["ETag"]).encode()).hexdigest()
            if store.get("inbox", version):
                continue
            try:
                fleet = "operator/" + ident(parts[1])
                if not (store.get(fleet, "connector") or {}).get("hash"):
                    continue
                if obj["Size"] > 100000:
                    raise ValueError("Feed file exceeds 100 KB.")
                raw = s3.get_object(Bucket=bucket, Key=key, IfMatch=obj["ETag"])["Body"].read().decode("utf-8-sig")
                if key.endswith(".csv"):
                    rows = list(csv.DictReader(io.StringIO(raw)))
                    for row in rows:
                        row["paise"] = int(row["paise"])
                else:
                    rows = json.loads(raw)
                if not isinstance(rows, list) or not 1 <= len(rows) <= 200:
                    raise ValueError("Expected 1–200 records.")
                events = [normalize(row) for row in rows]
                for index in range(0, len(events), 50):
                    enqueue(fleet, events[index:index + 50])
                accepted += len(events)
                store.put("inbox", version, {"accepted": len(events)})
            except (ValueError, KeyError, TypeError, UnicodeError):
                rejected += 1
                store.put("inbox", version, {"invalid": True})
                print("feed_file_rejected", key, flush=True)
    result = {"at": now(), "accepted": accepted, "rejected": rejected}
    store.put("system", "scheduled", result)
    print("scheduled_sync", pack(result), flush=True)
    return result


def scheduler():
    while True:
        try:
            sync_s3_feeds()
        except Exception as exc:
            print("scheduled_sync_error", type(exc).__name__, flush=True)
        time.sleep(900)


def limited(client):
    """Five failed/attempted authentication requests per five-minute window."""
    cutoff = time.time() - 300
    recent = [stamp for stamp in auth_attempts.get(client, []) if stamp > cutoff]
    auth_attempts[client] = recent
    if len(recent) >= 5:
        return True
    recent.append(time.time())
    return False


# Content Security Policy that allows CDN resources for the production frontend
CSP = (
    "default-src 'self'; "
    "script-src 'self' https://unpkg.com https://cdn.jsdelivr.net https://cdnjs.cloudflare.com 'unsafe-inline'; "
    "style-src 'self' https://unpkg.com https://cdnjs.cloudflare.com https://cdn.jsdelivr.net 'unsafe-inline'; "
    "font-src 'self' https://cdnjs.cloudflare.com; "
    "img-src 'self' https://*.tile.openstreetmap.org https://*.basemaps.cartocdn.com data:; "
    "connect-src 'self'; "
    "object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'"
)


class Handler(BaseHTTPRequestHandler):
    server_version = "TagMitra"
    sys_version = ""

    def send_payload(self, status, content_type, data, head=False):
        self.send_response(status)
        self.send_header("Content-Type", content_type + ("" if "charset=" in content_type else "; charset=utf-8"))
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store" if content_type.startswith("application/json") else "public, max-age=300")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Permissions-Policy", "geolocation=(self), camera=(), microphone=()")
        self.send_header("Content-Security-Policy", CSP)
        self.end_headers()
        if not head:
            self.wfile.write(data)

    def request(self, head=False):
        parsed = urlsplit(self.path)
        try:
            if not parsed.path.startswith("/api/"):
                name = parsed.path.strip("/") or "index.html"
                if name == "config.js":
                    data = b'window.GHOST_API="/api";'
                    content_type = "application/javascript"
                elif name in STATIC_FILES:
                    path = STATIC / name
                    if not path.exists():
                        self.send_payload(404, "text/plain", b"Not found", head)
                        return
                    data = path.read_bytes()
                    content_type = mimetypes.guess_type(str(path))[0] or "application/octet-stream"
                else:
                    # SPA fallback: serve index.html for unmatched routes
                    path = STATIC / "index.html"
                    data = path.read_bytes()
                    content_type = "text/html"
                self.send_payload(200, content_type, data, head)
                return

            size = int(self.headers.get("Content-Length", "0"))
            if size < 0 or size > 7_000_000:
                raise ValueError("Request exceeds the 5 MB statement limit.")
            raw = self.rfile.read(size) if size else b""
            body = json.loads(raw) if raw else {}
            headers = {key.lower(): value for key, value in self.headers.items()}
            bearer = headers.get("authorization", "").removeprefix("Bearer ")
            route = parsed.path[4:]
            method = self.command
            client = headers.get("x-forwarded-for", self.client_address[0]).split(",")[0].strip()
            cross_site = headers.get("sec-fetch-site") == "cross-site"
            if cross_site and method in ("POST", "DELETE") and not route.startswith("/feeds/"):
                status, result = 403, {"error": "Cross-site request blocked."}
            elif route in ("/local/register", "/local/login", "/local/logout",
                           "/local/reset-password") and method == "POST":
                if route not in ("/local/logout", "/local/reset-password") and limited(client):
                    status, result = 429, {"error": "Too many sign-in attempts. Wait five minutes and retry."}
                else:
                    status, result = authenticate(store, route, body, bearer)
            elif route == "/local/connected-feed-demo" and method == "POST":
                status, result = 202, private_sample(session(store, bearer))
            elif route == "/ocr" and method == "POST":
                claims = session(store, bearer)
                if claims.get("token_use") != "id":
                    status, result = 403, {"error": "Sign in to process a private statement image."}
                elif not os.getenv("INBOX"):
                    status, result = 503, {"error": "Private evidence storage is unavailable."}
                else:
                    document, content_type_ocr, extension = document_bytes(body.get("image"))
                    account = ident(claims["sub"])
                    key = "evidence/" + account + "/" + secrets.token_urlsafe(16) + "." + extension
                    s3 = boto3.client("s3")
                    s3.put_object(Bucket=os.environ["INBOX"], Key=key, Body=document,
                                  ContentType=content_type_ocr, ServerSideEncryption="AES256",
                                  Metadata={"owner": account, "purpose": "statement-ocr"})
                    result = extract(boto3.client("textract"), {"S3Object": {"Bucket": os.environ["INBOX"], "Name": key}})
                    result["evidence"] = {"stored": True, "retentionDays": 30, "format": content_type_ocr}
                    status = 200
            else:
                claims = session(store, bearer)
                config = {"mode": "ec2", "emailEnabled": bool(os.getenv("SENDER")),
                          "bucket": os.getenv("INBOX", "")}
                status, result = dispatch(store, enqueue, route, method,
                                          {key: values[0] for key, values in parse_qs(parsed.query).items()},
                                          headers, body, claims, config)
        except (ValueError, KeyError, TypeError, UnicodeError, json.JSONDecodeError) as exc:
            status, result = 400, {"error": str(exc)}
        except PermissionError as exc:
            status, result = 403, {"error": str(exc)}
        except Exception as exc:
            print("request_error", type(exc).__name__, flush=True)
            status, result = 500, {"error": "The service could not complete this request."}
        data = json.dumps(result, separators=(",", ":"), allow_nan=False).encode()
        self.send_payload(status, "application/json", data, head)

    do_GET = do_POST = do_DELETE = request

    def do_HEAD(self):
        self.request(head=True)

    def log_message(self, pattern, *args):
        print("access", self.client_address[0], pattern % args, flush=True)


if __name__ == "__main__":
    threading.Thread(target=worker, daemon=True).start()
    threading.Thread(target=scheduler, daemon=True).start()
    port = int(os.getenv("TAGMITRA_PORT", "8765"))
    print("tagmitra_ec2_ready", port, flush=True)
    ThreadingHTTPServer(("127.0.0.1", port), Handler).serve_forever()
