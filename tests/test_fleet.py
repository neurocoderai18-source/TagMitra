import importlib
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"fleet"))
from api import dispatch
from evidence import demo_events, evaluate, normalize, traccar
from service import accept, connection, reconcile, snapshot
from storage import LocalStore

class EvidenceTest(unittest.TestCase):
    def setUp(self):
        self.a,self.b,self.g=demo_events()
    def test_conflicting_then_supported_then_contradictory(self):
        self.assertIsNone(evaluate([self.a,self.b])[0]["flagged"])
        case=evaluate([self.g,self.b,self.a])[0]
        self.assertEqual(case["flagged"],self.b["id"])
        self.assertEqual(case["km"],39.2)
        other=dict(self.g,id="x",lat=18.713938,lon=73.645848,time=self.b["time"])
        case=evaluate([self.a,self.b,self.g,other])[0]
        self.assertEqual(case["status"],"conflicting_gps")
        self.assertIsNone(case["flagged"])
    def test_weak_fixes_and_other_vehicle(self):
        for fix in [dict(self.g,accuracy=10000),dict(self.g,vehicle="different"),dict(self.g,time="2026-11-24T09:12:00+00:00")]:
            self.assertIsNone(evaluate([self.a,self.b,fix])[0]["flagged"])
        self.assertFalse(evaluate([self.a,dict(self.b,vehicle="another")]))
    def test_normal_and_duplicate_and_same_second(self):
        self.assertFalse(evaluate([self.a,dict(self.b,time="2026-11-24T05:40:00+00:00")]))
        self.assertEqual(evaluate([self.a,dict(self.a,id="other")])[0]["status"],"duplicate_review")
        self.assertEqual(evaluate([self.a,dict(self.b,time=self.a["time"])])[0]["status"],"awaiting_gps")
    def test_validate_times_unknown_plazas_and_fix(self):
        for raw in [dict(self.a,time="2026-11-24T09:12:00"),dict(self.a,plaza="unknown"),dict(self.g,lat=float("nan"))]:
            with self.assertRaises(ValueError): normalize(raw)
        raw={"device":{"uniqueId":self.g["vehicle"]},"position":{"id":11,"valid":True,"fixTime":self.g["time"],"latitude":self.g["lat"],"longitude":self.g["lon"],"accuracy":0}}
        self.assertGreater(traccar(raw)["accuracy"],150)

class FlowTest(unittest.TestCase):
    def test_replay_restart_history_and_private_scope(self):
        with tempfile.TemporaryDirectory() as folder:
            db=LocalStore(Path(folder)/"state.sqlite")
            def enqueue(fleet,events,delay):
                for e in events: reconcile(db,fleet,e,"2026-11-24T04:00:00+00:00")
            claims={"sub":"fleet-a","token_use":"id"}
            code,key=dispatch(db,enqueue,"/connection","POST",{},{},{},claims,{})
            self.assertEqual(code,200)
            for r in [*demo_events(),*demo_events()]: accept(db,enqueue,"fleet-a",key["key"],r)
            snap=snapshot(LocalStore(db.path),"operator/fleet-a")
            self.assertEqual(snap["vehicles"][0]["events"],3)
            self.assertEqual([r["status"] for r in snap["cases"][0]["history"]],["awaiting_gps","review_charge"])
            self.assertFalse(snapshot(db,"operator/other")["cases"])
            self.assertEqual(dispatch(db,enqueue,"/fleet","GET",{},{},{},{},{})[0],403)
            connection(db,"operator/fleet-a","delete")
            with self.assertRaises(PermissionError): accept(db,enqueue,"fleet-a",key["key"],demo_events())
            with self.assertRaises(PermissionError): accept(db,enqueue,"other",key["key"],demo_events())

class CloudFlowTest(unittest.TestCase):
    def test_scheduled_s3_to_fifo_to_dynamo_and_retry(self):
        import boto3
        from moto import mock_aws
        with mock_aws(),patch.dict(os.environ,{"AWS_DEFAULT_REGION":"us-east-1","TABLE":"events","INBOX":"test-ghost-inbox","SENDER":""}):
            table=boto3.client("dynamodb")
            table.create_table(TableName="events",KeySchema=[dict(AttributeName="pk",KeyType="HASH"),dict(AttributeName="sk",KeyType="RANGE")],
                AttributeDefinitions=[dict(AttributeName=k,AttributeType="S") for k in ("pk","sk")],BillingMode="PAY_PER_REQUEST")
            sqs=boto3.client("sqs")
            fifo=sqs.create_queue(QueueName="test.fifo",Attributes={"FifoQueue":"true"})["QueueUrl"]
            delay=sqs.create_queue(QueueName="delay")["QueueUrl"]
            s3=boto3.client("s3");s3.create_bucket(Bucket="test-ghost-inbox")
            with patch.dict(os.environ,{"QUEUE":fifo,"DELAY":delay,"DELAY_ARN":"delay"}):
                cloud=importlib.import_module("cloud")
                connection(cloud.store,"operator/fleet-a","create")
                s3.put_object(Bucket="test-ghost-inbox",Key="feeds/fleet-a/input.json",Body=json.dumps(demo_events()).encode())
                self.assertEqual(cloud.sync({},None)["accepted"],3)
                self.assertEqual(cloud.sync({},None)["accepted"],0)
                msg=sqs.receive_message(QueueUrl=fifo)["Messages"][0]["Body"]
                record={"body":msg,"eventSourceARN":"fifo"}
                cloud.work({"Records":[record]},None);cloud.work({"Records":[record]},None)
                state=snapshot(cloud.store,"operator/fleet-a")
                self.assertEqual(state["cases"][0]["decision"]["flagged"],"FT-7042")
                self.assertEqual(state["cases"][0]["revision"],2)
                with patch.object(cloud, "forward") as relay:
                    cloud.work({"Records":[{"body":msg,"eventSourceARN":"delay",
                        "attributes":{"ApproximateFirstReceiveTimestamp":"1795500000123"}}]},None)
                    self.assertEqual(relay.call_args.args[0]["received"],"2026-11-24T06:00:00.123+00:00")

if __name__=="__main__": unittest.main()

