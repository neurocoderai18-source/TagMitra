import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "fleet"))
from api import dispatch
from evidence import demo_events
from local_login import authenticate, session
from service import reconcile
from storage import LocalStore


class JourneyTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.store = LocalStore(Path(folder.name) / "test.sqlite")
        self.events = []
        self.a, self.b, self.gps = demo_events()
        self.at = datetime.fromisoformat(self.gps["time"]).timestamp()
        self.body = {k:self.gps[k] for k in ("id","time","lat","lon","accuracy")}

    def route(self, path, body, operator="driver", method="POST"):
        def enqueue(fleet, events, delay):
            self.events.extend(events)
            for event in events:
                reconcile(self.store, fleet, event, datetime.now(timezone.utc).isoformat())
        claims = {"sub":operator,"token_use":"id"} if operator else {}
        return dispatch(self.store, enqueue, path, method, {}, {}, body, claims, {})

    def trip(self):
        vehicle = self.a["vehicle"]
        self.assertEqual(self.route("/vehicles", {"vehicle":vehicle,"issuer":"icici"})[0], 200)
        return self.route("/trips", {"vehicle":vehicle,"consent":"near-plaza-v1"})[1]["trip"]

    def test_private_trip_and_dispute_evidence(self):
        with patch("trips.time.time", return_value=self.at):
            trip = self.trip()
            fleet = "operator/driver"
            for toll in (self.a,self.b):
                reconcile(self.store, fleet, toll, self.gps["time"])
            fix = dict(self.body, trip=trip, vehicle="wrong", fleet="wrong")
            self.assertEqual(self.route("/fixes",fix,operator="stranger")[0],403)
            self.assertEqual(self.route("/fixes",fix,operator=None)[0],403)
            for _ in range(2):
                self.assertEqual(self.route("/fixes",fix),(202,{"accepted":1}))
            result = self.route("/fleet",{},method="GET")[1]
            case = result["cases"][0]["decision"]
            self.assertEqual(case["flagged"], self.b["id"])
            self.assertEqual(case["fixes"][0]["source"],"phone")
            self.assertEqual(result["vehicles"][0]["events"],3)
            self.assertEqual(self.route("/trips",{"trip":trip},method="DELETE")[0],200)
            self.assertEqual(self.route("/fixes",fix)[0],403)

    def test_consent_accuracy_radius_age_and_expiry(self):
        with patch("trips.time.time",return_value=self.at):
            self.assertEqual(self.route("/trips",{"vehicle":"unknown","consent":"near-plaza-v1"})[0],400)
            trip = self.trip()
            self.assertEqual(self.route("/trips",{"vehicle":self.a["vehicle"]})[0],400)
            for data in ({"lat":0,"lon":0},{"accuracy":300}):
                self.assertEqual(self.route("/fixes",dict(self.body,trip=trip,**data)),(202,{"accepted":0}))
            self.assertEqual(self.route("/fixes",dict(self.body,trip=trip,time=self.a["time"]))[0],400)
            self.assertEqual(len(self.events),0)
        with patch("trips.time.time",return_value=self.at+7201):
            self.assertEqual(self.route("/fixes",dict(self.body,trip=trip))[0],403)

    def test_local_account_lifecycle(self):
        user = {"username":"local-example","password":"local-test-password"}
        code, first = authenticate(self.store,"/local/register",user,"")
        self.assertEqual(code,200)
        account = session(self.store,first["value"])["sub"]
        self.assertEqual(authenticate(self.store,"/local/login",dict(user,password="incorrect-password"),"")[0],403)
        _, second = authenticate(self.store,"/local/login",user,"")
        self.assertEqual(session(self.store,second["value"])["sub"],account)
        authenticate(self.store,"/local/logout",{},first["value"])
        self.assertFalse(session(self.store,first["value"]))
