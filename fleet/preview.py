"""Loopback preview with durable SQLite evidence and delayed background delivery."""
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
from api import dispatch
from local_login import authenticate, session
from evidence import normalize
from service import now, reconcile, start_demo
from storage import LocalStore

ROOT = Path(__file__).resolve().parents[1]
STATE = Path(os.environ.get("GHOST_PREVIEW_STATE",ROOT/".local"))
STATE.mkdir(exist_ok=True)
store = LocalStore(STATE/"fleet.sqlite")
jobs = queue.Queue()

def enqueue(fleet, events, delay=0):
    def submit():
        jobs.put((fleet,events,now()))
    if delay:
        timer = threading.Timer(delay,submit)
        timer.daemon = True
        timer.start()
    else:
        submit()

def private_demo(claims):
    """Local-only stand-in for an authorised FASTag export and tracker."""
    account = claims.get("sub") if claims.get("token_use")=="id" else None
    if not account:
        raise PermissionError("Sign in before running the connected-feed demo.")
    fleet = "operator/" + account
    profiles = store.rows(fleet, "profile/")
    if not profiles:
        raise ValueError("Add a vehicle before running the connected-feed demo.")
    vehicle = profiles[0]["vehicle"]
    run = secrets.token_hex(5)
    base = datetime.now(timezone.utc) - timedelta(minutes=4)
    tolls = [
        normalize(dict(kind="toll", id="LOCAL-"+run+"-A", vehicle=vehicle, plaza="540003",
                       paise=19000, time=base.isoformat(timespec="milliseconds"))),
        normalize(dict(kind="toll", id="LOCAL-"+run+"-B", vehicle=vehicle, plaza="540005",
                       paise=17500, time=(base+timedelta(minutes=4)).isoformat(timespec="milliseconds"))),
    ]
    tracker = normalize(dict(kind="gps", id="LOCAL-"+run+"-GPS", vehicle=vehicle,
                             lat=18.8011, lon=73.2854, accuracy=12,
                             time=(base+timedelta(seconds=10)).isoformat(timespec="milliseconds")))
    tracker["source"] = "tracker"
    enqueue(fleet, tolls)
    enqueue(fleet, [tracker], delay=6)
    return {"run":run, "vehicle":vehicle}

def worker():
    while True:
        fleet,events,received = jobs.get()
        try:
            for event in events:
                reconcile(store,fleet,event,received)
        finally:
            jobs.task_done()

class Handler(BaseHTTPRequestHandler):
    def request(self):
        parsed = urlsplit(self.path)
        host = self.headers.get("Host", "")
        if host not in {f"127.0.0.1:{self.server.server_port}", f"localhost:{self.server.server_port}"}:
            self.send_error(403)
            return
        if self.headers.get("Origin") not in (None, "http://"+host):
            self.send_error(403)
            return
        if not parsed.path.startswith("/api/"):
            name = parsed.path.strip("/") or "index.html"
            if name not in {"index.html","desk.js","journey.js","audit.js","desk.css","config.js"}:
                self.send_error(404)
                return
            path = ROOT/"console"/name
            data = path.read_bytes()
            status,typ=200,mimetypes.guess_type(str(path))[0] or "application/octet-stream"
        else:
            try:
                size=int(self.headers.get("Content-Length","0"))
                if size<0 or size>100000:
                    raise ValueError("Invalid request size.")
                body=json.loads(self.rfile.read(size)) if size else {}
                headers={k.lower():v for k,v in self.headers.items()}
                bearer=headers.get("authorization","").removeprefix("Bearer ")
                route=parsed.path[4:]
                if route in ("/local/register","/local/login","/local/logout") and self.command=="POST":
                    status,result=authenticate(store,route,body,bearer)
                elif route=="/ocr" and self.command=="POST":
                    status,result=501,{"error":"Statement-image OCR is activated by Amazon Textract after AWS deployment. Use CSV or JSON in the local preview."}
                elif route=="/local/connected-feed-demo" and self.command=="POST":
                    status,result=202,private_demo(session(store,bearer))
                else:
                    status,result=dispatch(store,enqueue,route,self.command,
                        {k:v[0] for k,v in parse_qs(parsed.query).items()},headers,body,session(store,bearer),
                        dict(mode="local",emailEnabled=False))
            except ValueError as e:
                status,result=400,{"error":str(e)}
            data,typ=json.dumps(result).encode(),"application/json"
        self.send_response(status)
        self.send_header("Content-Type",typ+"; charset=utf-8")
        self.send_header("Content-Length",str(len(data)))
        self.send_header("Cache-Control","no-store")
        self.end_headers()
        self.wfile.write(data)
    do_GET = do_POST = do_DELETE = request

if __name__=="__main__":
    threading.Thread(target=worker,daemon=True).start()
    def schedule():
        while True:
            slot=start_demo(store,enqueue)
            store.put("system","scheduled",dict(at=now(),run=slot,accepted=0,rejected=0))
            time.sleep(900)
    threading.Thread(target=schedule,daemon=True).start()
    port=int(os.environ.get("GHOST_PORT","8765"))
    print(f"http://127.0.0.1:{port}",flush=True)
    ThreadingHTTPServer(("127.0.0.1",port),Handler).serve_forever()

