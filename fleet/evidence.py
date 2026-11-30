"""Reconcile crossing times (never bank posting times) with tracker fixes."""
import hashlib
import json
import math
import re
from datetime import datetime, timezone
from pathlib import Path

from geo import haversine

ROOT = Path(__file__).resolve().parent
catalog = ROOT / "netc_corridor.json"
if not catalog.exists():
    catalog = ROOT.parent / "data" / "netc_corridor.json"
PLAZAS = {p["plazaId"]: p for p in json.loads(catalog.read_text(encoding="utf-8"))}
SPEED_BOUND = 180  # screening assumption, not a legal speed or proof of fraud
CLOCK_MARGIN = 60  # allow up to a minute of clock error per source
PLAZA_RADIUS_KM = 1
ID = re.compile(r"[A-Za-z0-9_.-]{1,80}")

def ident(value):
    if not isinstance(value, str) or not ID.fullmatch(value):
        raise ValueError("Use a stable identifier of 1–80 letters, digits, dots, dashes or underscores.")
    return value

def utc(value):
    try:
        dt = datetime.fromisoformat(value)
        if dt.tzinfo is None:
            raise ValueError
        return dt.astimezone(timezone.utc).isoformat(timespec="milliseconds")
    except (TypeError, ValueError, OverflowError):
        raise ValueError("Provide the original event time with a timezone.") from None

def stamp(value):
    return datetime.fromisoformat(value).timestamp()

def number(value, lo, hi):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not lo <= value <= hi:
        raise ValueError("Measurement out of range.")
    return value

def normalize(raw):
    if not isinstance(raw, dict):
        raise ValueError("Expected an event object.")
    e = {k: ident(raw.get(k)) for k in ("id", "vehicle")}
    e["kind"] = raw.get("kind")
    e["time"] = utc(raw.get("time"))
    if e["kind"] == "toll":
        if not isinstance(raw.get("plaza"), str) or raw["plaza"] not in PLAZAS:
            raise ValueError("Unknown plaza. Map the provider plaza identifier to the catalogue first.")
        amount = number(raw.get("paise"), 1, 100000000)
        if not isinstance(amount, int):
            raise ValueError("Provide an integer amount in paise.")
        e.update(plaza=raw["plaza"], paise=amount)
    elif e["kind"] == "gps":
        e.update(lat=number(raw.get("lat"), -90, 90), lon=number(raw.get("lon"), -180, 180),
                 accuracy=number(raw.get("accuracy"), 0.01, 100000))
    else:
        raise ValueError("Expected toll or gps.")
    return e

def traccar(raw):
    pos, device = raw.get("position", {}), raw.get("device", {})
    if not isinstance(pos, dict) or not isinstance(device, dict) or pos.get("valid") is not True:
        raise ValueError("Expected a valid Traccar position and device.")
    if not pos.get("id"):
        raise ValueError("Missing Traccar position ID.")
    return normalize(dict(kind="gps", id=str(pos["id"]), vehicle=device.get("uniqueId"),
                          time=pos.get("fixTime"), lat=pos.get("latitude"), lon=pos.get("longitude"),
                          accuracy=pos.get("accuracy") or 100000))

def separation(a, b):
    return haversine(a["lat"], a["lon"], b["lat"], b["lon"])

def gps_vote(fix, toll):
    seconds = abs(stamp(fix["time"]) - stamp(toll["time"]))
    if seconds > 300 or fix["accuracy"] > 150:
        return None
    km = separation(fix, PLAZAS[toll["plaza"]])
    if seconds <= 60 and km + fix["accuracy"]/1000 <= PLAZA_RADIUS_KM:
        return "near"
    possible = (seconds + 2*CLOCK_MARGIN) * SPEED_BOUND / 3600 + PLAZA_RADIUS_KM + fix["accuracy"]/1000
    return "far" if km > possible else None

def evaluate(events, trigger=None):
    tolls = sorted((e for e in events if e["kind"] == "toll"), key=lambda e:(e["time"], e["id"]))
    fixes = [e for e in events if e["kind"] == "gps"]
    cases = []
    for i, a in enumerate(tolls):
        for b in tolls[i+1:]:
            if a["vehicle"] != b["vehicle"]:
                continue
            gap = stamp(b["time"])-stamp(a["time"])
            if gap > 21600:
                break
            if trigger:
                if trigger["kind"]=="toll" and trigger["id"] not in (a["id"], b["id"]):
                    continue
                if trigger["kind"]=="gps" and min(abs(stamp(trigger["time"])-stamp(t["time"])) for t in (a,b))>300:
                    continue
            km = separation(PLAZAS[a["plaza"]], PLAZAS[b["plaza"]])
            speed = max(0, km-2*PLAZA_RADIUS_KM)*3600/(gap+2*CLOCK_MARGIN)
            duplicate = a["plaza"] == b["plaza"] and a["paise"] == b["paise"] and gap <= 120
            if not duplicate and speed <= SPEED_BOUND:
                continue
            key = hashlib.sha256(json.dumps([a["vehicle"], sorted([a["id"], b["id"]])]).encode()).hexdigest()[:20]
            case = dict(id=key, vehicle=a["vehicle"], tolls=[a,b], km=round(km,1), seconds=round(gap),
                        minSpeed=math.floor(speed), status="duplicate_review" if duplicate else "awaiting_gps",
                        flagged=None, fixes=[], kind="Possible duplicate" if duplicate else "Conflicting crossings")
            if not duplicate:
                votes = [set(), set()]
                for f in sorted(fixes, key=lambda e:(e["time"], e["id"])):
                    if f["vehicle"] != a["vehicle"]:
                        continue
                    result = [gps_vote(f,t) for t in (a,b)]
                    if any(result):
                        case["fixes"].append(dict(f, assessment=result))
                        for idx, vote in enumerate(result):
                            if vote:
                                votes[idx].add(vote)
                for idx in (0,1):
                    if votes[idx] == {"far"} and votes[1-idx] == {"near"}:
                        case.update(status="review_charge", flagged=(a,b)[idx]["id"])
                if any(len(v)>1 for v in votes):
                    case["status"] = "conflicting_gps"
            cases.append(case)
    return cases

def demo_events():
    base = {"vehicle":"MH-DEMO-07"}
    return [normalize(dict(base, **e)) for e in [
        dict(kind="toll", id="FT-7041", plaza="540003", paise=19000, time="2026-11-24T09:12:00+05:30"),
        dict(kind="toll", id="FT-7042", plaza="540005", paise=17500, time="2026-11-24T09:16:00+05:30"),
        dict(kind="gps", id="GPS-1842", lat=18.8011, lon=73.2854, accuracy=12, time="2026-11-24T09:12:10+05:30")
    ]]

