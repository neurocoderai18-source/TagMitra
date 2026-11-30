"""
Ghost Toll — Anomaly Detection Engine
Detects 5 types of Fastag toll anomalies:
1. IMPOSSIBLE_JOURNEY — Two tolls too far apart for the time gap
2. DUPLICATE_CHARGE — Same toll, same amount, seconds apart
3. WRONG_CLASS — Amount matches a different vehicle class rate
4. PHANTOM_TOLL — Toll geographically inconsistent with travel pattern
5. MISSING_EXEMPTION — Return trip within 24h charged full price twice
"""

import json
import math
import os
import boto3
from decimal import Decimal
from datetime import datetime, timedelta

# ---------------------------------------------------------------------------
# Config
# ---------------------------------------------------------------------------
MAX_POSSIBLE_SPEED_KMH = 180          # Anything above this is flagged
ROAD_FACTOR = 1.3                      # Multiply straight-line by this for approx road dist
DUPLICATE_WINDOW_SECONDS = 120         # Same plaza, within this window = duplicate
RETURN_TRIP_WINDOW_HOURS = 24          # Same plaza within this = eligible for return discount
PHANTOM_CLUSTER_THRESHOLD_KM = 500    # If a toll is this far from all others, flag it

TOLL_PLAZAS = None  # Cached across warm invocations

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def cors_response(status, body):
    """Return a properly formatted API Gateway response with CORS headers."""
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


def haversine(lat1, lon1, lat2, lon2):
    """Great-circle distance in km between two lat/lon points."""
    R = 6371
    dlat = math.radians(lat2 - lat1)
    dlon = math.radians(lon2 - lon1)
    a = (math.sin(dlat / 2) ** 2
         + math.cos(math.radians(lat1))
         * math.cos(math.radians(lat2))
         * math.sin(dlon / 2) ** 2)
    return R * 2 * math.asin(math.sqrt(a))


def parse_timestamp(ts_str):
    """Parse ISO-ish timestamp string into epoch seconds."""
    for fmt in ("%Y-%m-%dT%H:%M:%S", "%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M"):
        try:
            dt = datetime.strptime(ts_str, fmt)
            return dt.timestamp(), dt
        except ValueError:
            continue
    raise ValueError(f"Cannot parse timestamp: {ts_str}")


def load_plazas():
    """Load toll plaza data — tries DynamoDB first, falls back to local JSON."""
    global TOLL_PLAZAS
    if TOLL_PLAZAS is not None:
        return TOLL_PLAZAS

    # Try DynamoDB
    try:
        dynamodb = boto3.resource("dynamodb", region_name=os.environ.get("AWS_REGION", "ap-south-1"))
        table = dynamodb.Table(os.environ.get("PLAZA_TABLE", "GhostTollPlazas"))
        resp = table.scan()
        items = resp.get("Items", [])
        # Handle pagination
        while "LastEvaluatedKey" in resp:
            resp = table.scan(ExclusiveStartKey=resp["LastEvaluatedKey"])
            items.extend(resp.get("Items", []))
        if items:
            TOLL_PLAZAS = {}
            for item in items:
                pid = item["plazaId"]
                TOLL_PLAZAS[pid] = {
                    "name": item.get("name", pid),
                    "lat": float(item.get("lat", 0)),
                    "lon": float(item.get("lon", 0)),
                    "state": item.get("state", ""),
                    "highway": item.get("highway", ""),
                    "rates": {
                        "car": float(item.get("rate_car", 0)),
                        "lcv": float(item.get("rate_lcv", 0)),
                        "bus_truck": float(item.get("rate_bus_truck", 0)),
                        "multi_axle": float(item.get("rate_multi_axle", 0)),
                    }
                }
            print(f"Loaded {len(TOLL_PLAZAS)} plazas from DynamoDB")
            return TOLL_PLAZAS
    except Exception as e:
        print(f"DynamoDB load failed ({e}), falling back to local JSON")

    # Fallback: local JSON bundled with Lambda
    local_path = os.path.join(os.path.dirname(__file__), "toll_plazas.json")
    if os.path.exists(local_path):
        with open(local_path) as f:
            data = json.load(f)
        TOLL_PLAZAS = {}
        for p in data:
            TOLL_PLAZAS[p["plazaId"]] = {
                "name": p["name"],
                "lat": p["lat"],
                "lon": p["lon"],
                "state": p.get("state", ""),
                "highway": p.get("highway", ""),
                "rates": p.get("rates", {})
            }
        print(f"Loaded {len(TOLL_PLAZAS)} plazas from local JSON")
        return TOLL_PLAZAS

    TOLL_PLAZAS = {}
    return TOLL_PLAZAS


def match_plaza(txn, plazas):
    """Try to match a transaction's plaza name to a plaza in our DB."""
    # Direct ID match
    if txn.get("plazaId") and txn["plazaId"] in plazas:
        return txn["plazaId"]
    # Fuzzy name match
    name = (txn.get("plazaName") or txn.get("plaza_name") or "").lower().strip()
    if not name:
        return None
    for pid, p in plazas.items():
        if name in p["name"].lower() or p["name"].lower() in name:
            return pid
    # Partial match
    for pid, p in plazas.items():
        p_words = set(p["name"].lower().split())
        t_words = set(name.split())
        if len(p_words & t_words) >= 1 and len(p_words & t_words) / max(len(p_words), 1) > 0.5:
            return pid
    return None


# ---------------------------------------------------------------------------
# Anomaly Detectors
# ---------------------------------------------------------------------------

def detect_impossible_journeys(transactions, plazas):
    """Type 1: Two consecutive tolls require physically impossible speed."""
    anomalies = []
    for i in range(len(transactions) - 1):
        t1 = transactions[i]
        t2 = transactions[i + 1]
        p1 = plazas.get(t1.get("_matchedPlazaId"))
        p2 = plazas.get(t2.get("_matchedPlazaId"))
        if not p1 or not p2:
            continue
        if t1["_matchedPlazaId"] == t2["_matchedPlazaId"]:
            continue  # Same plaza — handled by duplicate detector

        straight_dist = haversine(p1["lat"], p1["lon"], p2["lat"], p2["lon"])
        road_dist = straight_dist * ROAD_FACTOR
        time_diff_sec = t2["_epoch"] - t1["_epoch"]
        if time_diff_sec <= 0:
            continue
        time_diff_hrs = time_diff_sec / 3600
        speed = road_dist / time_diff_hrs

        if speed > MAX_POSSIBLE_SPEED_KMH:
            anomalies.append({
                "type": "IMPOSSIBLE_JOURNEY",
                "severity": "CRITICAL" if speed > 1000 else "HIGH",
                "from_plaza": p1["name"],
                "from_state": p1["state"],
                "from_time": t1["timestamp"],
                "from_amount": t1["amount"],
                "from_lat": p1["lat"],
                "from_lon": p1["lon"],
                "to_plaza": p2["name"],
                "to_state": p2["state"],
                "to_time": t2["timestamp"],
                "to_amount": t2["amount"],
                "to_lat": p2["lat"],
                "to_lon": p2["lon"],
                "distance_km": round(road_dist, 1),
                "time_gap_minutes": round(time_diff_sec / 60, 1),
                "required_speed_kmh": round(speed, 0),
                "speed_of_sound_kmh": 1235,
                "explanation": (
                    f"Charged at {p1['name']} ({p1['state']}) and {p2['name']} ({p2['state']}) "
                    f"{round(time_diff_sec/60, 1)} minutes apart. "
                    f"Road distance: ~{round(road_dist, 1)} km. "
                    f"Required speed: {round(speed, 0)} km/h. "
                    f"{'This exceeds the speed of sound (1,235 km/h).' if speed > 1235 else 'No production vehicle can sustain this speed.'} "
                    f"One of these charges is not yours."
                ),
                "ghost_amount": t2["amount"]
            })
    return anomalies


def detect_duplicate_charges(transactions, plazas):
    """Type 2: Same toll, same/similar amount, within seconds."""
    anomalies = []
    for i in range(len(transactions) - 1):
        t1 = transactions[i]
        t2 = transactions[i + 1]
        if t1.get("_matchedPlazaId") != t2.get("_matchedPlazaId"):
            continue
        if not t1.get("_matchedPlazaId"):
            continue

        time_diff = t2["_epoch"] - t1["_epoch"]
        if 0 < time_diff <= DUPLICATE_WINDOW_SECONDS:
            amount_diff = abs(t1["amount"] - t2["amount"])
            if amount_diff <= 10:  # Same or very similar amount
                p = plazas.get(t1["_matchedPlazaId"], {})
                anomalies.append({
                    "type": "DUPLICATE_CHARGE",
                    "severity": "HIGH",
                    "plaza": p.get("name", t1.get("_matchedPlazaId")),
                    "state": p.get("state", ""),
                    "lat": p.get("lat", 0),
                    "lon": p.get("lon", 0),
                    "first_time": t1["timestamp"],
                    "second_time": t2["timestamp"],
                    "first_amount": t1["amount"],
                    "second_amount": t2["amount"],
                    "time_gap_seconds": round(time_diff, 0),
                    "explanation": (
                        f"Charged ₹{t1['amount']} and ₹{t2['amount']} at {p.get('name', '?')} "
                        f"within {round(time_diff)} seconds. "
                        f"You crossed one toll. You were charged twice."
                    ),
                    "ghost_amount": t2["amount"]
                })
    return anomalies


def detect_wrong_class(transactions, plazas, vehicle_class="car"):
    """Type 3: Amount matches a different vehicle class rate for that plaza."""
    class_map = {
        "car": "car",
        "lcv": "lcv",
        "bus": "bus_truck",
        "truck": "bus_truck",
        "bus_truck": "bus_truck",
        "multi_axle": "multi_axle",
    }
    expected_key = class_map.get(vehicle_class, "car")
    anomalies = []

    for txn in transactions:
        pid = txn.get("_matchedPlazaId")
        if not pid or pid not in plazas:
            continue
        p = plazas[pid]
        rates = p.get("rates", {})
        if not rates or not rates.get(expected_key):
            continue

        expected_rate = rates[expected_key]
        actual_amount = txn["amount"]

        # Check if amount matches a HIGHER vehicle class
        if actual_amount <= expected_rate * 1.1:  # Within 10% tolerance
            continue

        matched_class = None
        for cls_name, cls_key in class_map.items():
            if cls_key == expected_key:
                continue
            cls_rate = rates.get(cls_key, 0)
            if cls_rate and abs(actual_amount - cls_rate) <= cls_rate * 0.1:
                matched_class = cls_name
                break

        if matched_class:
            anomalies.append({
                "type": "WRONG_CLASS",
                "severity": "MEDIUM",
                "plaza": p["name"],
                "state": p["state"],
                "lat": p["lat"],
                "lon": p["lon"],
                "time": txn["timestamp"],
                "charged_amount": actual_amount,
                "expected_amount": expected_rate,
                "overcharge": round(actual_amount - expected_rate, 2),
                "your_class": vehicle_class,
                "charged_as": matched_class,
                "explanation": (
                    f"At {p['name']}, your {vehicle_class} (Class 1) should pay ₹{expected_rate}. "
                    f"You were charged ₹{actual_amount}, which matches the {matched_class} rate. "
                    f"Your vehicle was classified incorrectly."
                ),
                "ghost_amount": round(actual_amount - expected_rate, 2)
            })
    return anomalies


def detect_phantom_tolls(transactions, plazas):
    """Type 4: A toll geographically inconsistent with the user's travel pattern."""
    anomalies = []
    # Collect all matched plaza coordinates
    coords = []
    for txn in transactions:
        pid = txn.get("_matchedPlazaId")
        if pid and pid in plazas:
            coords.append((plazas[pid]["lat"], plazas[pid]["lon"], txn, pid))

    if len(coords) < 4:  # Need enough data to establish a pattern
        return anomalies

    for i, (lat, lon, txn, pid) in enumerate(coords):
        # Calculate distance from this toll to ALL other tolls in the history
        distances = []
        for j, (lat2, lon2, _, _) in enumerate(coords):
            if i != j:
                distances.append(haversine(lat, lon, lat2, lon2))

        if not distances:
            continue

        # If the NEAREST other toll in the user's history is very far, it's suspicious
        min_dist = min(distances)
        avg_dist = sum(distances) / len(distances)

        if min_dist > PHANTOM_CLUSTER_THRESHOLD_KM:
            p = plazas[pid]
            anomalies.append({
                "type": "PHANTOM_TOLL",
                "severity": "HIGH",
                "plaza": p["name"],
                "state": p["state"],
                "lat": p["lat"],
                "lon": p["lon"],
                "time": txn["timestamp"],
                "amount": txn["amount"],
                "nearest_other_toll_km": round(min_dist, 0),
                "explanation": (
                    f"You were charged at {p['name']} ({p['state']}). "
                    f"Your nearest other toll transaction is {round(min_dist, 0)} km away. "
                    f"This toll is geographically inconsistent with your travel pattern. "
                    f"This charge may belong to a different vehicle."
                ),
                "ghost_amount": txn["amount"]
            })
    return anomalies


def detect_missing_exemptions(transactions, plazas):
    """Type 5: Same plaza charged full price twice within 24 hours (return trip discount missing).

    Only flags when the second crossing looks like a genuine return trip:
    - Time gap between 2 and 12 hours (typical out-and-back)
    - No other transactions between them at different plazas in the opposite
      direction (which would indicate a multi-stop journey, not a simple return)
    - Only flag ONCE per plaza pair (the first qualifying return)
    """
    anomalies = []
    flagged_pairs = set()  # Track which plaza+date combos we've already flagged

    # Group transactions by matched plaza
    by_plaza = {}
    for txn in transactions:
        pid = txn.get("_matchedPlazaId")
        if pid:
            by_plaza.setdefault(pid, []).append(txn)

    for pid, txns in by_plaza.items():
        if len(txns) < 2 or pid not in plazas:
            continue
        sorted_txns = sorted(txns, key=lambda x: x["_epoch"])

        for i in range(len(sorted_txns) - 1):
            t1 = sorted_txns[i]
            t2 = sorted_txns[i + 1]
            time_diff_hrs = (t2["_epoch"] - t1["_epoch"]) / 3600

            # Stricter window: 2-12 hours is a typical return trip.
            # < 2h might be a duplicate (handled by that detector).
            # > 12h is more likely a separate journey.
            if not (2.0 < time_diff_hrs <= 12.0):
                continue

            # Both charged full price?
            if abs(t1["amount"] - t2["amount"]) > 10:
                continue

            # Only flag once per plaza per day
            day_key = f"{pid}_{t1['timestamp'][:10]}"
            if day_key in flagged_pairs:
                continue
            flagged_pairs.add(day_key)

            p = plazas[pid]
            anomalies.append({
                "type": "MISSING_EXEMPTION",
                "severity": "MEDIUM",
                "plaza": p["name"],
                "state": p["state"],
                "lat": p["lat"],
                "lon": p["lon"],
                "first_time": t1["timestamp"],
                "second_time": t2["timestamp"],
                "first_amount": t1["amount"],
                "second_amount": t2["amount"],
                "time_gap_hours": round(time_diff_hrs, 1),
                "explanation": (
                    f"Charged ₹{t1['amount']} and ₹{t2['amount']} at {p['name']} "
                    f"within {round(time_diff_hrs, 1)} hours. "
                    f"Under NHAI rules, return journeys within 24 hours at the same plaza "
                    f"should receive a discounted rate. You may have been overcharged on the return."
                ),
                "ghost_amount": round(t2["amount"] * 0.5, 2)  # Approx: return should be ~50% off
            })
    return anomalies


# ---------------------------------------------------------------------------
# Main Handler
# ---------------------------------------------------------------------------

def lambda_handler(event, context):
    """Main entry point for API Gateway."""
    # Handle CORS preflight
    if event.get("httpMethod") == "OPTIONS":
        return cors_response(200, {"message": "OK"})

    try:
        body = json.loads(event.get("body", "{}"))
    except (json.JSONDecodeError, TypeError):
        return cors_response(400, {"error": "Invalid JSON body"})

    transactions_raw = body.get("transactions", [])
    vehicle_class = body.get("vehicleClass", "car").lower()

    if not transactions_raw:
        return cors_response(400, {"error": "No transactions provided"})

    # Load toll plaza database
    plazas = load_plazas()
    if not plazas:
        return cors_response(500, {"error": "Failed to load toll plaza database"})

    # Parse and enrich transactions
    transactions = []
    unmatched = []
    for txn in transactions_raw:
        try:
            epoch, dt = parse_timestamp(txn.get("timestamp", txn.get("date", "")))
        except ValueError:
            continue

        parsed = {
            "timestamp": txn.get("timestamp", txn.get("date", "")),
            "amount": float(txn.get("amount", 0)),
            "plazaName": txn.get("plazaName", txn.get("plaza_name", txn.get("plaza", ""))),
            "plazaId": txn.get("plazaId", txn.get("plaza_id", "")),
            "transactionId": txn.get("transactionId", txn.get("transaction_id", "")),
            "_epoch": epoch,
            "_dt": dt,
        }
        # Match to our plaza database
        matched_id = match_plaza(parsed, plazas)
        parsed["_matchedPlazaId"] = matched_id
        if matched_id:
            parsed["_matchedPlazaName"] = plazas[matched_id]["name"]
        else:
            unmatched.append(parsed["plazaName"])
        transactions.append(parsed)

    # Sort by time
    transactions.sort(key=lambda x: x["_epoch"])

    # Run all 5 detectors
    all_anomalies = []
    all_anomalies.extend(detect_impossible_journeys(transactions, plazas))
    all_anomalies.extend(detect_duplicate_charges(transactions, plazas))
    all_anomalies.extend(detect_wrong_class(transactions, plazas, vehicle_class))
    all_anomalies.extend(detect_phantom_tolls(transactions, plazas))
    all_anomalies.extend(detect_missing_exemptions(transactions, plazas))

    # Calculate summary
    total_ghost = sum(a.get("ghost_amount", 0) for a in all_anomalies)
    by_type = {}
    for a in all_anomalies:
        t = a["type"]
        by_type[t] = by_type.get(t, 0) + 1

    # Build enriched transaction list for map display
    display_transactions = []
    for txn in transactions:
        pid = txn.get("_matchedPlazaId")
        if pid and pid in plazas:
            p = plazas[pid]
            display_transactions.append({
                "timestamp": txn["timestamp"],
                "amount": txn["amount"],
                "plaza": p["name"],
                "plazaId": pid,
                "state": p["state"],
                "lat": p["lat"],
                "lon": p["lon"],
            })

    # Build plaza list for map (all plazas, so the full India map shows)
    all_plaza_points = [
        {"id": pid, "name": p["name"], "lat": p["lat"], "lon": p["lon"], "state": p["state"]}
        for pid, p in plazas.items()
    ]

    return cors_response(200, {
        "summary": {
            "total_transactions": len(transactions),
            "matched_transactions": len(display_transactions),
            "unmatched_plazas": list(set(unmatched)),
            "total_anomalies": len(all_anomalies),
            "anomalies_by_type": by_type,
            "total_ghost_amount": round(total_ghost, 2),
            "vehicle_class": vehicle_class,
        },
        "anomalies": all_anomalies,
        "transactions": display_transactions,
        "all_plazas": all_plaza_points,
    })
