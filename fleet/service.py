import hashlib
import os
import secrets
import time
from datetime import datetime, timedelta, timezone
from evidence import PLAZAS, demo_events, evaluate, ident, normalize, traccar

def now():
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")

def route_info(store, a, b):
    pair = "|".join([a["plaza"], b["plaza"]])
    cached = store.get("routes",pair)
    if cached:
        return cached
    if not os.getenv("ROUTING"):
        return {"available":False}
    import boto3
    from botocore.config import Config
    stops = [PLAZAS[e["plaza"]] for e in (a,b)]
    try:
        client = boto3.client("geo-routes", config=Config(read_timeout=3,connect_timeout=2,retries={"total_max_attempts":1}))
        r = client.calculate_routes(Origin=[stops[0]["lon"],stops[0]["lat"]], Destination=[stops[1]["lon"],stops[1]["lat"]],
                                    TravelMode="Car",LegAdditionalFeatures=["Summary"], TravelStepType="Default")
        meters = sum(leg["VehicleLegDetails"]["Summary"]["Overview"]["Distance"] for leg in r["Routes"][0]["Legs"])
        result = {"available":True,"km":round(meters/1000,1)}
    except Exception as exc:
        print("route_unavailable", type(exc).__name__)
        result = {"available":False}
    store.put("routes",pair,result,days=1)
    return result

def reconcile(store, fleet, event, received, notify=None):
    vehicle = event["vehicle"]
    pk = f"{fleet}/vehicle/{vehicle}"
    days = 1 if fleet.startswith("demo/") else 90
    sk = f"event/{event['kind']}/{event['id']}"
    first = store.put(pk,sk,dict(event,received=received),once=True,days=days)
    if not first:
        saved = store.get(pk,sk)
        if not saved or any(saved.get(k)!=v for k,v in event.items()):
            print("reused_event_id_with_different_payload")
            return
        received = saved["received"]
    # Day partitions keep a late backfill independent of the age of the rest of the fleet.
    at = datetime.fromisoformat(event["time"])
    day_key = pk+"/"+at.date().isoformat()
    store.put(day_key,sk,dict(event,received=received),once=True,days=days)
    dates = {(at+timedelta(hours=h)).date().isoformat() for h in (-7,0,7)}
    records = [r for date in sorted(dates) for r in store.rows(pk+"/"+date,"event/")]
    vehicle_state = store.get(fleet,"vehicle/"+vehicle) or {"vehicle":vehicle,"events":0}
    # A retried delivery may resume after any write. Count a record by its stable ID.
    # The FIFO worker processes one record at a time within a fleet.
    if first or not store.get(pk,"counted/"+sk):
        marker=store.get(pk,"counted/"+sk) or {"total":vehicle_state["events"]+1}
        store.put(pk,"counted/"+sk,marker,once=True,days=days)
    else:
        marker=store.get(pk,"counted/"+sk)
    vehicle_state["events"]=max(vehicle_state["events"],marker["total"])
    store.put(fleet,"vehicle/"+vehicle,vehicle_state,days=days)
    if event["kind"]=="toll":
        last=store.get(fleet,"last-toll") or {}
        if received>last.get("received",""):
            store.put(fleet,"last-toll",{"received":received},days=days)
    for case in evaluate(records,trigger=event):
        case_key = "case/"+case["id"]
        old = store.get(fleet,case_key)
        # Bound the display payload. All original observations remain independently stored.
        case["fixCount"] = len(case["fixes"])
        case["fixes"] = case["fixes"][-8:]
        if not old or old["decision"] != case:
            revision = old["revision"]+1 if old else 1
            entry = dict(revision=revision,at=now(),status=case["status"],flagged=case["flagged"],
                         eventId=event["id"], evidence=[f["id"] for f in case["fixes"]])
            rev_key = f"revision/{case['id']}/{revision:06d}"
            store.put(fleet,rev_key,entry,once=True,days=days)
            state = dict(decision=case, revision=revision,
                         road=(old["road"] if old else route_info(store,*case["tolls"])))
            store.put(fleet,case_key,state,days=days)
        if notify and case["status"] in ("review_charge","duplicate_review"):
            notify(fleet, case)
    health = dict(checked=now(),received=received,vehicle=vehicle)
    store.put(fleet,"health",health,days=days)
    print("checked_through",health["checked"])

def snapshot(store, fleet):
    cases = store.rows(fleet,"case/")
    for item in cases:
        case = item["decision"]
        item["history"] = store.rows(fleet,"revision/"+case["id"]+"/")
        item["places"] = [dict(name=PLAZAS[t["plaza"]]["name"], state=PLAZAS[t["plaza"]]["state"],
                               lat=PLAZAS[t["plaza"]]["lat"], lon=PLAZAS[t["plaza"]]["lon"]) for t in case["tolls"]]
    return dict(cases=cases,vehicles=store.rows(fleet,"vehicle/"),health=store.get(fleet,"health"),
                scheduled=store.get("system","scheduled") if fleet.startswith("demo/") else None)

def start_demo(store, enqueue, slot=None):
    slot = slot or str(int(time.time())//10)
    fleet = "demo/"+ident(slot)
    if not store.get(fleet,"started"):
        a,b,g = demo_events()
        # Retry-safe if interrupted between sends. The history uses stable source IDs.
        enqueue(fleet,[a,b],0)
        enqueue(fleet,[g],10)
        store.put(fleet,"started",{"at":now()},days=1)
    return slot

def connection(store, fleet, action):
    if action=="delete":
        store.put(fleet,"connector",{"hash":None})
        return {"active":False}
    if action=="get":
        return {"active":bool((store.get(fleet,"connector") or {}).get("hash"))}
    key = secrets.token_urlsafe(32)
    store.put(fleet,"connector",{"hash":hashlib.sha256(key.encode()).hexdigest()},days=365)
    return {"active":True,"key":key}

def accept(store, enqueue, fleet_id, supplied, body, tracker=False):
    fleet = "operator/"+ident(fleet_id)
    digest = (store.get(fleet,"connector") or {}).get("hash")
    if not digest or not secrets.compare_digest(digest,hashlib.sha256(supplied.encode()).hexdigest()):
        raise PermissionError("Invalid or revoked feed key.")
    rows = body if isinstance(body,list) else [body]
    if not 1<=len(rows)<=50:
        raise ValueError("Send 1–50 records per request.")
    events = [traccar(r) if tracker and isinstance(r,dict) else normalize(r) for r in rows]
    enqueue(fleet,events,0)
    return {"accepted":len(events)}

