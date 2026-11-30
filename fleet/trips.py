"""Vehicle setup and consent-scoped browser fixes for a signed-in operator."""
import secrets
import time
from evidence import PLAZAS, ident, normalize, separation, stamp

RADIUS_KM = 2
TRIP_SECONDS = 2 * 3600

def register(store, fleet, body):
    vehicle = ident(body.get("vehicle"))
    issuer = body.get("issuer", "other")
    if issuer not in ("icici", "sbi", "hdfc", "other"):
        raise ValueError("Choose a listed issuer.")
    profile = dict(vehicle=vehicle, issuer=issuer)
    store.put(fleet, "profile/" + vehicle, profile, days=365)
    return profile

def begin(store, fleet, body):
    vehicle = ident(body.get("vehicle"))
    if not (store.get(fleet, "profile/" + vehicle) or store.get(fleet, "vehicle/" + vehicle)):
        raise ValueError("Select a vehicle from your provider or save it before starting a trip.")
    if body.get("consent") != "near-plaza-v1":
        raise ValueError("Confirm phone location sharing for this trip.")
    trip = secrets.token_urlsafe(24)
    started = time.time()
    store.put(fleet, "trip/" + trip, dict(vehicle=vehicle, started=started,
              expires=started + TRIP_SECONDS, consent=body["consent"]), once=True, days=1)
    return dict(trip=trip, expires=int(started + TRIP_SECONDS))

def end(store, fleet, body):
    key = "trip/" + ident(body.get("trip"))
    if store.get(fleet, key):
        store.put(fleet, key, {"closed": True}, days=1)
    return {"active": False}

def ingest(store, enqueue, fleet, body):
    trip = ident(body.get("trip"))
    session = store.get(fleet, "trip/" + trip) or {}
    now = time.time()
    if session.get("expires", 0) <= now:
        raise PermissionError("This trip has ended. Start a new trip to use GPS.")
    fix = normalize(dict(kind="gps", vehicle=session["vehicle"], id="phone-" + trip + "-" + ident(body.get("id")),
                         time=body.get("time"), lat=body.get("lat"), lon=body.get("lon"), accuracy=body.get("accuracy")))
    captured = stamp(fix["time"])
    if not session["started"] - 5 <= captured <= now + 5:
        raise ValueError("The fix must be captured during this trip.")
    if fix["accuracy"] > 150 or all(separation(fix, p) > RADIUS_KM for p in PLAZAS.values()):
        return {"accepted": 0}
    fix["source"] = "phone"
    enqueue(fleet, [fix], 0)
    return {"accepted": 1}
