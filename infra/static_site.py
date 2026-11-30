"""Build a no-backend public demo for S3 Static Website Hosting.

This package is an explicit fallback when an AWS account blocks Lambda creation.
It contains only synthetic evidence; it never accepts personal data, location,
or credentials. The full server-backed template remains in package.py.
"""
import json
import shutil
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "fleet"))
from audit import analyze, demo_rows  # noqa: E402
from evidence import PLAZAS, demo_events  # noqa: E402
from service import reconcile, snapshot  # noqa: E402
from storage import LocalStore  # noqa: E402


def snapshots():
    """Materialize the same two-stage evidence decision used by the live demo."""
    with tempfile.TemporaryDirectory() as folder:
        store = LocalStore(Path(folder) / "demo.sqlite")
        fleet = "demo/static"
        first, second, gps = demo_events()
        received = datetime.now(timezone.utc)
        reconcile(store, fleet, first, received.isoformat(timespec="milliseconds"))
        reconcile(store, fleet, second, (received + timedelta(seconds=1)).isoformat(timespec="milliseconds"))
        waiting = snapshot(store, fleet)
        reconcile(store, fleet, gps, (received + timedelta(seconds=5)).isoformat(timespec="milliseconds"))
        resolved = snapshot(store, fleet)
    return waiting, resolved


def static_api(waiting, resolved, report, catalog):
    fixtures = json.dumps({"waiting": waiting, "resolved": resolved, "audit": report,
                           "catalog": catalog, "plazas": list(PLAZAS.values())}, separators=(",", ":"))
    return """\"use strict\";
// Public S3 fallback. Synthetic fixtures are labelled; visitor-provided
// statement rows and optional GPS fixes stay in localStorage on this device.
window.GHOST_API = \"/ghost-api\";
(() => {
  const data = %s;
  window.GHOST_STATIC_CATALOG = data.catalog;
  let began = 0;
  const nativeFetch = window.fetch.bind(window);
  const json = (value, status=200) => new Response(JSON.stringify(value), {status, headers:{\"content-type\":\"application/json\"}});
  const load = () => { try { return JSON.parse(localStorage.getItem(\"ghost-toll-on-device-v1\")) || {profiles:[],fixes:[],audit:null}; } catch { return {profiles:[],fixes:[],audit:null}; } };
  const save = state => localStorage.setItem(\"ghost-toll-on-device-v1\", JSON.stringify(state));
  const clone = value => JSON.parse(JSON.stringify(value));
  const fleet = () => { const state=load(),events=state.fixes.length;if(state.demoStarted){const view=clone((Date.now()-state.demoStarted)>=4500?data.resolved:data.waiting),vehicle=state.demoVehicle;view.cases.forEach(item=>{item.decision.vehicle=vehicle;item.decision.tolls.forEach(toll=>toll.vehicle=vehicle);});view.vehicles=state.profiles.map(profile=>({vehicle:profile.vehicle,events:profile.vehicle===vehicle?2:events}));view.health={...(view.health||{}),vehicle,checked:new Date().toISOString()};return {...view,fleet:\"on-device workspace (this browser)\",connection:{active:false},profiles:state.profiles,tollReceived:new Date().toISOString(),alerts:false};}return {cases:[],vehicles:state.profiles.map(profile=>({vehicle:profile.vehicle,events})),health:events?{checked:new Date().toISOString()}:null,fleet:\"on-device workspace (this browser)\",connection:{active:false},profiles:state.profiles,tollReceived:null,alerts:false}; };
  window.fetch = async (input, init={}) => {
    const uri = new URL(typeof input === \"string\" ? input : input.url, location.href);
    if (!uri.pathname.startsWith(\"/ghost-api\")) return nativeFetch(input, init);
    const path = uri.pathname.slice(10) || \"/\";
    const method = (init.method || \"GET\").toUpperCase();
    let payload={};try { payload=init.body ? JSON.parse(init.body) : {}; } catch { return json({error:\"Expected JSON.\"},400); }
    if (path === \"/config\") return json({mode:\"static\", emailEnabled:false, phoneRadiusKm:1.2, plazas:data.plazas.map(p=>({name:p.name,lat:p.lat,lon:p.lon}))});
    if (path === \"/demo\" && method === \"POST\") { began = Date.now(); return json({run:\"synthetic-s3-demo\"}); }
    if (path === \"/demo\" && method === \"GET\") return json((Date.now()-began) >= 4500 ? data.resolved : data.waiting);
    if (path === \"/audit/demo\" && method === \"GET\") return json(data.audit);
    if (path === \"/fleet\" && method === \"GET\") return json(fleet());
    if (path === \"/vehicles\" && method === \"POST\") { const vehicle=String(payload.vehicle||\"\").trim();if(!/^[A-Za-z0-9_.-]{1,80}$/.test(vehicle))return json({error:\"Use 1–80 letters, digits, dots, dashes or underscores for the vehicle ID.\"},400);const state=load(),profile={vehicle,issuer:[\"other\",\"hdfc\",\"icici\",\"sbi\"].includes(payload.issuer)?payload.issuer:\"other\"};state.profiles=[...state.profiles.filter(item=>item.vehicle!==vehicle),profile];save(state);return json(profile); }
    if (path === \"/local/connected-feed-demo\" && method === \"POST\") { const state=load(),vehicle=String(payload.vehicle||state.profiles[0]?.vehicle||\"\");if(!state.profiles.some(profile=>profile.vehicle===vehicle))return json({error:\"Add a vehicle before starting the provider demo.\"},400);state.demoStarted=Date.now();state.demoVehicle=vehicle;save(state);return json({run:\"on-device-provider-demo\",vehicle},202); }
    if (path === \"/audits\" && method === \"POST\") { try { const report=window.GHOST_STATIC_AUDIT(payload.transactions,payload.vehicleClass);const state=load();state.audit=report;save(state);return json(report,201); } catch(error) { return json({error:error.message||\"Could not analyse this statement.\"},400); } }
    if (path === \"/audits\" && method === \"GET\") { const audit=load().audit;return json(audit||{empty:true}); }
    if (path === \"/trips\" && method === \"POST\") return json({trip:\"device-\"+Date.now(),expires:Math.floor(Date.now()/1000)+1800},201);
    if (path === \"/trips\" && method === \"DELETE\") return json({ended:true});
    if (path === \"/fixes\" && method === \"POST\") { const state=load(),fix={time:payload.time,lat:Number(payload.lat),lon:Number(payload.lon),accuracy:Number(payload.accuracy),vehicle:\"on-device\"};if(!Number.isFinite(fix.lat)||!Number.isFinite(fix.lon)||!Number.isFinite(fix.accuracy))return json({error:\"Invalid GPS fix.\"},400);state.fixes=[...state.fixes.slice(-99),fix];save(state);return json({accepted:fix.accuracy<=150,storedOnDevice:true}); }
    return json({error:\"This public S3 build does not expose provider or bank endpoints. It keeps statement rows and GPS fixes on this device.\"},403);
  };
})();
""" % fixtures


def main():
    out = ROOT / "dist" / "ghost-toll-s3-demo"
    out.mkdir(parents=True, exist_ok=True)
    for name in ("desk.js", "journey.js", "audit.js", "browser-audit.js", "desk.css"):
        shutil.copy2(ROOT / "console" / name, out / name)
    html = (ROOT / "console" / "index.html").read_text(encoding="utf-8")
    html = html.replace('<script defer src="config.js"></script>', '<script defer src="static-api.js"></script><script defer src="browser-audit.js"></script>')
    (out / "index.html").write_text(html, encoding="utf-8")
    waiting, resolved = snapshots()
    report = dict(analyze(demo_rows(), "car"), synthetic=True)
    curated = json.loads((ROOT / "data" / "toll_plazas.json").read_text(encoding="utf-8"))
    national = json.loads((ROOT / "data" / "national_toll_reference.json").read_text(encoding="utf-8"))
    catalog = {p["plazaId"]: p for p in curated}
    catalog.update({p["plazaId"]: p for p in national})
    (out / "static-api.js").write_text(static_api(waiting, resolved, report, catalog), encoding="utf-8")
    print(out)
    for path in sorted(out.iterdir()):
        print(path.name, path.stat().st_size, "bytes")


if __name__ == "__main__":
    main()
