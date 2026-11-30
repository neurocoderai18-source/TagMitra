"""Private FASTag history audit.

This module deliberately produces *review findings*, not legal conclusions.  A
statement only establishes what was debited; the owner or issuer must still
verify a disputed transaction against the lane record.
"""
import json
import math
import re
from datetime import datetime, timezone
from pathlib import Path

from geo import haversine

ROOT = Path(__file__).resolve().parents[1]
# The 40-row curated set powers the fixed demo cases and is deliberately
# loaded first so its documented demo tariffs win where names overlap.  The
# national reference adds the remaining publicly listed plazas for matching
# and map context.
_CURATED = json.loads((ROOT / "data" / "toll_plazas.json").read_text(encoding="utf-8"))
_NATIONAL = json.loads((ROOT / "data" / "national_toll_reference.json").read_text(encoding="utf-8"))
CATALOG = {p["plazaId"]: p for p in _CURATED}
CATALOG.update({p["plazaId"]: p for p in _NATIONAL})
SPEED_LIMIT_KMH = 180
DUPLICATE_SECONDS = 60
RETURN_HOURS = 24
PHANTOM_KM = 500
CLASS_NAMES = {"car": "Car / jeep / van", "lcv": "LCV", "bus_truck": "Bus / truck", "multi_axle": "Multi-axle"}


def _time(value):
    if not isinstance(value, str):
        raise ValueError("Each transaction needs an ISO date and time.")
    value = value.strip().replace("Z", "+00:00")
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        raise ValueError("Use an ISO date and time, for example 2026-11-14T14:32:00+05:30.") from None
    # Bank exports frequently omit the offset. FASTag timestamps are interpreted as IST.
    if parsed.tzinfo is None:
        from datetime import timedelta
        parsed = parsed.replace(tzinfo=timezone(timedelta(hours=5, minutes=30)))
    return parsed.astimezone(timezone.utc)


def _money(value):
    try:
        amount = float(value)
    except (ValueError, TypeError):
        raise ValueError("Each transaction needs a positive amount in rupees.") from None
    if not 0 < amount <= 100000:
        raise ValueError("A transaction amount is outside the supported range.")
    return round(amount, 2)


def _match(value):
    name = re.sub(r"\s+", " ", str(value or "").casefold()).strip()
    if not name:
        return None
    for ident, plaza in CATALOG.items():
        candidate = plaza["name"].casefold()
        if name == ident.casefold() or name in candidate or candidate in name:
            return ident
    words = set(re.findall(r"[a-z0-9]+", name))
    best = None
    for ident, plaza in CATALOG.items():
        other = set(re.findall(r"[a-z0-9]+", plaza["name"].casefold()))
        overlap = len(words & other)
        if overlap and overlap / max(len(other), 1) >= .5:
            best = ident
            break
    return best


def normalize(rows):
    if not isinstance(rows, list) or not 1 <= len(rows) <= 500:
        raise ValueError("Upload 1–500 transaction rows.")
    output, unmatched = [], []
    for index, raw in enumerate(rows, 1):
        if not isinstance(raw, dict):
            continue
        name = raw.get("plazaName", raw.get("plaza_name", raw.get("plaza", raw.get("toll", ""))))
        ident = raw.get("plazaId") if raw.get("plazaId") in CATALOG else _match(name)
        row = {
            "id": str(raw.get("transaction_id", raw.get("transactionId", raw.get("id", "ROW-" + str(index)))))[:100],
            "time": _time(raw.get("timestamp", raw.get("date", raw.get("datetime", raw.get("time"))))),
            "amount": _money(raw.get("amount", raw.get("amt", raw.get("debit")))),
            "plaza": ident,
            "sourcePlaza": str(name or ident or "Unmatched toll")[:160],
        }
        if not ident:
            unmatched.append(row["sourcePlaza"])
        output.append(row)
    if not output:
        raise ValueError("No valid transaction rows were found.")
    return sorted(output, key=lambda x: (x["time"], x["id"])), sorted(set(unmatched))


def _ref(txn):
    plaza = CATALOG[txn["plaza"]]
    return {"transaction": txn["id"], "plaza": plaza["name"], "state": plaza["state"],
            "amount": txn["amount"], "time": txn["time"].isoformat(), "lat": plaza["lat"], "lon": plaza["lon"]}


def _finding(kind, severity, amount, title, explanation, transactions, **details):
    return dict(id="audit-" + str(len(transactions)) + "-" + kind.lower(), type=kind, severity=severity,
                title=title, amount=round(amount, 2), explanation=explanation,
                transactions=[_ref(t) for t in transactions], **details)


def analyze(rows, vehicle_class="car"):
    if vehicle_class not in CLASS_NAMES:
        raise ValueError("Choose a supported vehicle class.")
    rows, unmatched = normalize(rows)
    findings = []
    used = set()
    # Type 1: impossible consecutive movement. Distance is a conservative road-distance estimate
    # until Location Service is enabled in the deployed environment.
    for a, b in zip(rows, rows[1:]):
        if not a["plaza"] or not b["plaza"] or a["plaza"] == b["plaza"]:
            continue
        seconds = (b["time"] - a["time"]).total_seconds()
        if seconds <= 0:
            continue
        straight = haversine(CATALOG[a["plaza"]]["lat"], CATALOG[a["plaza"]]["lon"], CATALOG[b["plaza"]]["lat"], CATALOG[b["plaza"]]["lon"])
        # A road must be at least the straight-line length, so this is intentionally conservative.
        speed = straight * 3600 / seconds
        if speed > SPEED_LIMIT_KMH:
            findings.append(_finding("IMPOSSIBLE_JOURNEY", "critical" if speed > 1000 else "high", b["amount"],
                "Impossible journey", f"The minimum straight-line journey requires {round(speed):,} km/h. Road distance can only be longer; review the later debit.", [a, b],
                distanceKm=round(straight, 1), timeMinutes=round(seconds / 60, 1), requiredSpeed=round(speed), reviewTransaction=b["id"]))
            used.add(b["id"])
    # Type 2: reader/settlement duplicate, same plaza and same amount within one minute.
    for a, b in zip(rows, rows[1:]):
        if a["plaza"] and a["plaza"] == b["plaza"] and abs(a["amount"] - b["amount"]) <= 1 and 0 < (b["time"] - a["time"]).total_seconds() <= DUPLICATE_SECONDS:
            gap = round((b["time"] - a["time"]).total_seconds())
            findings.append(_finding("DUPLICATE_CHARGE", "high", b["amount"], "Duplicate debit", f"Two matching debits appeared at the same plaza {gap} seconds apart. Ask the issuer to verify the second transaction.", [a, b], timeSeconds=gap, reviewTransaction=b["id"]))
            used.add(b["id"])
    # Type 3: a published higher vehicle-class tariff matches the debit.
    for row in rows:
        if not row["plaza"]:
            continue
        rates = CATALOG[row["plaza"]].get("rates", {})
        expected = rates.get(vehicle_class)
        if not expected or row["amount"] <= expected * 1.05:
            continue
        matched = next((klass for klass, rate in rates.items() if klass != vehicle_class and abs(row["amount"] - rate) <= max(2, rate * .03)), None)
        if matched:
            findings.append(_finding("WRONG_CLASS", "high", row["amount"] - expected, "Possible wrong vehicle class", f"This {CLASS_NAMES[vehicle_class]} profile is expected to pay ₹{expected:.0f}; the ₹{row['amount']:.0f} debit matches the {CLASS_NAMES[matched]} rate. Verify the plaza tariff effective on that date.", [row], expectedAmount=expected, chargedAs=matched, reviewTransaction=row["id"]))
            used.add(row["id"])
    # Type 4: an isolated debit far from every other known crossing.
    known = [row for row in rows if row["plaza"]]
    if len(known) >= 4:
        for row in known:
            distances = [haversine(CATALOG[row["plaza"]]["lat"], CATALOG[row["plaza"]]["lon"], CATALOG[other["plaza"]]["lat"], CATALOG[other["plaza"]]["lon"])
                         for other in known if other is not row]
            nearest = min(distances) if distances else 0
            if nearest > PHANTOM_KM:
                findings.append(_finding("PHANTOM_TOLL", "high", row["amount"], "Isolated toll debit", f"This plaza is {round(nearest):,} km from the nearest other known crossing in this statement. It is inconsistent with the observed travel pattern and should be checked.", [row], nearestKm=round(nearest), reviewTransaction=row["id"]))
                used.add(row["id"])
    # Type 5: a simple same-day out-and-back pair, with no other plaza in between.
    for i, first in enumerate(rows):
        if not first["plaza"]:
            continue
        for second in rows[i + 1:]:
            hours = (second["time"] - first["time"]).total_seconds() / 3600
            if hours > RETURN_HOURS:
                break
            if second["plaza"] != first["plaza"] or hours < 2 or abs(second["amount"] - first["amount"]) > 1:
                continue
            between = rows[i + 1:rows.index(second)]
            if any(row["plaza"] and row["plaza"] != first["plaza"] for row in between):
                continue
            findings.append(_finding("MISSING_EXEMPTION", "medium", second["amount"] / 2, "Check return-trip entitlement", f"Two full-rate debits at the same plaza occurred {hours:.1f} hours apart without an intervening plaza. Check whether your issuer, pass, or local concession entitled the return crossing to a discount.", [first, second], timeHours=round(hours, 1), reviewTransaction=second["id"]))
            used.add(second["id"])
            break
    severity = {"critical": 0, "high": 1, "medium": 2}
    findings.sort(key=lambda f: (severity[f["severity"]], -f["amount"], f["type"]))
    for index, finding in enumerate(findings, 1):
        finding["id"] = "audit-" + str(index) + "-" + finding["type"].lower()
    return {
        "summary": {"transactions": len(rows), "matched": len(known), "unmatched": unmatched,
                    "findings": len(findings), "atRisk": round(sum(f["amount"] for f in findings), 2), "vehicleClass": vehicle_class},
        "findings": findings,
        "transactions": [{**_ref(row), "matched": bool(row["plaza"])} for row in rows if row["plaza"]],
        "plazas": [{"id": ident, "name": p["name"], "state": p["state"], "lat": p["lat"], "lon": p["lon"]} for ident, p in CATALOG.items()],
    }


def demo_rows():
    """Clearly-labelled synthetic history used in the public demo, not a real statement."""
    return [
        {"transaction_id":"N-01","plazaName":"Kherki Daula","amount":155,"timestamp":"2026-08-02T08:00:00+05:30"},
        {"transaction_id":"N-02","plazaName":"Shahjahanpur","amount":125,"timestamp":"2026-08-02T10:40:00+05:30"},
        {"transaction_id":"N-03","plazaName":"Kherki Daula","amount":155,"timestamp":"2026-08-05T08:30:00+05:30"},
        {"transaction_id":"G-IMP","plazaName":"Krishnagiri","amount":110,"timestamp":"2026-08-05T08:35:00+05:30"},
        {"transaction_id":"G-DUP-1","plazaName":"Paranur","amount":135,"timestamp":"2026-08-12T09:14:22+05:30"},
        {"transaction_id":"G-DUP-2","plazaName":"Paranur","amount":135,"timestamp":"2026-08-12T09:14:28+05:30"},
        {"transaction_id":"G-CLASS","plazaName":"Kherki Daula","amount":530,"timestamp":"2026-08-18T08:00:00+05:30"},
        {"transaction_id":"G-PHANTOM","plazaName":"Bhubaneswar","amount":110,"timestamp":"2026-08-22T11:30:00+05:30"},
        {"transaction_id":"G-RETURN-1","plazaName":"Kundli","amount":95,"timestamp":"2026-08-30T07:00:00+05:30"},
        {"transaction_id":"G-RETURN-2","plazaName":"Kundli","amount":95,"timestamp":"2026-08-30T14:00:00+05:30"},
    ]
