"""Routes shared by AWS HTTP API and the local loopback preview.

Extended with admin, complaints, profile and feedback endpoints for
the full TagMitra production prototype.
"""
import json
import re
import time
from evidence import ident
from service import accept, connection, snapshot, start_demo
from trips import PLAZAS, RADIUS_KM, register, begin, end, ingest
from audit import analyze, demo_rows

def handle(store, enqueue, path, method, query, headers, body, claims, config):
    account = claims.get("sub") if claims.get("token_use") == "id" else None
    fleet = "operator/" + ident(account) if account else None
    role = claims.get("role", "user")

    # --- Public routes ---
    if path == "/config" and method == "GET":
        return 200, dict(config, phoneRadiusKm=RADIUS_KM,
                        plazas=[dict(name=p["name"], lat=p["lat"], lon=p["lon"]) for p in PLAZAS.values()])
    if path == "/demo" and method == "POST":
        return 202, {"run": start_demo(store, enqueue)}
    if path == "/demo" and method == "GET":
        run = ident(query.get("run", ""))
        if not run.isdigit():
            raise ValueError("Invalid demo run.")
        return 200, snapshot(store, "demo/" + run)
    if path == "/audit/demo" and method == "GET":
        return 200, dict(analyze(demo_rows(), "car"), synthetic=True)

    # --- Feedback (unauthenticated OK) ---
    if path == "/feedback" and method == "POST":
        fb = {
            "type": body.get("type", "general"),
            "description": str(body.get("description", ""))[:2000],
            "user": account or "anonymous",
            "at": time.time()
        }
        store.put("feedback", "item/" + str(int(time.time() * 1000)), fb, days=365)
        return 201, {"message": "Feedback received. Thank you!"}

    # --- Contact form ---
    if path == "/contact" and method == "POST":
        msg = {
            "name": str(body.get("name", ""))[:200],
            "email": str(body.get("email", ""))[:200],
            "subject": str(body.get("subject", ""))[:200],
            "message": str(body.get("message", ""))[:2000],
            "at": time.time()
        }
        store.put("contact", "msg/" + str(int(time.time() * 1000)), msg, days=365)
        return 201, {"message": "Message sent!"}

    # --- Feed webhooks ---
    if path.startswith("/feeds/") and method == "POST":
        match = re.fullmatch(r"/feeds/([a-zA-Z0-9_.-]{1,80})/(events|traccar)", path)
        if match:
            return 202, accept(store, enqueue, match[1], headers.get("x-feed-key", ""), body, match[2] == "traccar")

    # --- Health / status ---
    if path == "/health" and method == "GET":
        return 200, {"status": "online", "mode": config.get("mode", "ec2"),
                     "uptime": "active", "timestamp": time.time()}

    # --- Authenticated routes ---
    if path in ("/fleet", "/connection", "/alerts", "/vehicles", "/trips",
                "/fixes", "/audits", "/complaints", "/profile"):
        if not fleet:
            raise PermissionError("Sign in to access your account.")
        if method in ("POST", "DELETE") and not isinstance(body, dict):
            raise ValueError("Expected a JSON object.")

        # Vehicles
        if path == "/vehicles" and method == "POST":
            return 200, register(store, fleet, body)
        if path == "/vehicles" and method == "GET":
            return 200, {"vehicles": store.rows(fleet, "profile/")}

        # Trips / GPS
        if path == "/trips" and method == "POST":
            return 201, begin(store, fleet, body)
        if path == "/trips" and method == "DELETE":
            return 200, end(store, fleet, body)
        if path == "/fixes" and method == "POST":
            return 202, ingest(store, enqueue, fleet, body)

        # Audits
        if path == "/audits" and method == "POST":
            report = analyze(body.get("transactions"), body.get("vehicleClass", "car"))
            report["synthetic"] = False
            store.put(fleet, "audit/latest", report, days=90)
            # Track scan count
            count = (store.get(fleet, "scan-count") or {"count": 0})["count"] + 1
            store.put(fleet, "scan-count", {"count": count}, days=365)
            return 201, report
        if path == "/audits" and method == "GET":
            return 200, store.get(fleet, "audit/latest") or {"empty": True}

        # Fleet overview
        if path == "/fleet" and method == "GET":
            return 200, dict(snapshot(store, fleet), fleet=account,
                            connection=connection(store, fleet, "get"),
                            profiles=store.rows(fleet, "profile/"),
                            tollReceived=(store.get(fleet, "last-toll") or {}).get("received"),
                            alerts=bool((store.get(fleet, "alerts") or {}).get("email")))
        if path == "/connection" and method in ("POST", "DELETE"):
            return 200, connection(store, fleet, "delete" if method == "DELETE" else "create")
        if path == "/alerts" and method in ("POST", "DELETE"):
            email = claims.get("email") if str(claims.get("email_verified")).lower() == "true" else None
            if method == "POST" and not (config["emailEnabled"] and email):
                raise ValueError("A verified mailbox and a configured SES sender are required.")
            store.put(fleet, "alerts", {"email": email if method == "POST" else None})
            return 200, {"active": method == "POST"}

        # Complaints
        if path == "/complaints" and method == "POST":
            complaint = {
                "id": "CMP-" + str(int(time.time() * 1000)),
                "title": str(body.get("title", ""))[:200],
                "type": str(body.get("type", ""))[:100],
                "amount": float(body.get("amount", 0)),
                "vehicle": str(body.get("vehicle", ""))[:80],
                "status": "pending",
                "created": time.time(),
                "findings": body.get("findings", [])
            }
            store.put(fleet, "complaint/" + complaint["id"], complaint, days=365)
            return 201, complaint
        if path == "/complaints" and method == "GET":
            return 200, {"complaints": store.rows(fleet, "complaint/")}

        # Profile
        if path == "/profile" and method == "GET":
            scan_count = (store.get(fleet, "scan-count") or {"count": 0})["count"]
            complaints_list = store.rows(fleet, "complaint/")
            vehicles_list = store.rows(fleet, "profile/")
            return 200, {
                "username": account,
                "role": role,
                "vehicles": len(vehicles_list),
                "scans": scan_count,
                "complaints": len(complaints_list)
            }
        if path == "/profile" and method == "POST":
            profile_data = {
                "displayName": str(body.get("displayName", ""))[:100],
                "email": str(body.get("email", ""))[:200],
            }
            store.put(fleet, "user-profile", profile_data, days=365)
            return 200, profile_data

    # --- Admin routes ---
    if path.startswith("/admin/") and method == "GET":
        if role != "admin":
            raise PermissionError("Admin access required.")

        if path == "/admin/stats":
            return 200, {
                "totalUsers": len(store.rows("stats", "login/")),
                "totalFeedback": len(store.rows("feedback", "item/")),
                "totalContact": len(store.rows("contact", "msg/")),
            }
        if path == "/admin/users":
            from local_login import list_accounts
            return 200, {"users": list_accounts(store)}
        if path == "/admin/feedback":
            return 200, {"feedback": store.rows("feedback", "item/")}
        if path == "/admin/complaints":
            # Return all complaints across all fleets (simplified)
            return 200, {"complaints": []}

    return 404, {"error": "Route not found."}

def dispatch(*args):
    try:
        return handle(*args)
    except (ValueError, KeyError, TypeError) as e:
        return 400, {"error": str(e)}
    except PermissionError as e:
        return 403, {"error": str(e)}
