"""Quick local server integration test."""
import sys, os, threading, time, urllib.request, urllib.error, json

os.environ["TAGMITRA_PORT"] = "8767"
os.environ.pop("TABLE", None)

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "fleet"))

import ec2_server
from http.server import ThreadingHTTPServer

passed = 0
failed = 0

def run():
    ec2_server.threading.Thread(target=ec2_server.worker, daemon=True).start()
    ec2_server.threading.Thread(target=ec2_server.scheduler, daemon=True).start()
    srv = ThreadingHTTPServer(("127.0.0.1", 8767), ec2_server.Handler)
    print("server_bound 8767", flush=True)
    srv.serve_forever()

t = threading.Thread(target=run, daemon=True)
t.start()
time.sleep(4)
print("Thread alive:", t.is_alive())

def test(method, path, body=None, headers=None, expect=200):
    global passed, failed
    url = "http://127.0.0.1:8767" + path
    try:
        req = urllib.request.Request(url, method=method)
        if body:
            req.data = json.dumps(body).encode()
            req.add_header("Content-Type", "application/json")
        if headers:
            for k, v in headers.items():
                req.add_header(k, v)
        with urllib.request.urlopen(req, timeout=5) as r:
            data = r.read().decode()
            status_ok = "PASS" if r.status == expect else "FAIL"
            if status_ok == "PASS":
                passed += 1
            else:
                failed += 1
            print(f"  {status_ok} {method:4s} {path:40s} => {r.status}, len={len(data)}")
            if len(data) < 300:
                print(f"       body: {data[:200]}")
            return data
    except urllib.error.HTTPError as e:
        body_text = e.read().decode()[:200]
        status_ok = "PASS" if e.code == expect else "FAIL"
        if status_ok == "PASS":
            passed += 1
        else:
            failed += 1
        print(f"  {status_ok} {method:4s} {path:40s} => HTTP {e.code}: {body_text}")
        return None
    except Exception as e:
        failed += 1
        print(f"  FAIL {method:4s} {path:40s} => ERROR: {e}")
        return None

print("\n=== STATIC FILES ===")
test("GET", "/")
test("GET", "/tagmitra.css")
test("GET", "/tagmitra-app.js")
test("GET", "/config.js")

print("\n=== PUBLIC API ===")
test("GET", "/api/health")
test("GET", "/api/config")

print("\n=== AUTHENTICATION ===")
test("POST", "/api/local/register", {"username": "tester1", "password": "SecurePass12!"})
resp = test("POST", "/api/local/login", {"username": "tester1", "password": "SecurePass12!"})
token = json.loads(resp).get("value") if resp else None
print(f"  Token obtained: {bool(token)}")

if token:
    H = {"Authorization": f"Bearer {token}"}

    print("\n=== AUTH-PROTECTED ENDPOINTS ===")
    test("GET", "/api/vehicles", headers=H)
    test("GET", "/api/profile", headers=H)
    test("GET", "/api/complaints", headers=H)

    print("\n=== DEMO DATA ===")
    test("POST", "/api/demo", body={}, headers=H, expect=202)
    test("GET", "/api/audit/demo", headers=H)

    print("\n=== FEEDBACK & CONTACT ===")
    test("POST", "/api/feedback", body={"message": "Great!"}, headers=H, expect=201)
    test("POST", "/api/contact", body={"name": "Test", "email": "a@b.com", "message": "Hi"}, headers=H, expect=201)

print("\n=== SPA FALLBACK ===")
test("GET", "/some/unknown/route")

print("\n=== PASSWORD RESET ===")
test("POST", "/api/local/reset-password", {"username": "tester1", "newPassword": "NewSecurePass1234!"})

print(f"\n{'='*50}")
print(f"RESULTS: {passed} passed, {failed} failed out of {passed+failed}")
print(f"{'='*50}")
