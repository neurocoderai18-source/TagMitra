"""Append-only evidence and revisions. FIFO serializes decisions per fleet."""
import json
import os
import sqlite3
import time
from contextlib import contextmanager

def pack(value):
    return json.dumps(value, sort_keys=True, separators=(",",":"), allow_nan=False)

class LocalStore:
    def __init__(self, path):
        self.path = str(path)
        with self.db() as db:
            db.execute("CREATE TABLE IF NOT EXISTS records (pk TEXT, sk TEXT, body TEXT, expiry INTEGER, PRIMARY KEY(pk,sk))")
    @contextmanager
    def db(self):
        conn = sqlite3.connect(self.path, timeout=15)
        try:
            with conn:
                yield conn
        finally:
            conn.close()
    def get(self, pk, sk):
        with self.db() as db:
            row = db.execute("SELECT body FROM records WHERE pk=? AND sk=? AND expiry>?", (pk,sk,time.time())).fetchone()
        return json.loads(row[0]) if row else None
    def put(self, pk, sk, body, once=False, days=90):
        with self.db() as db:
            db.execute("DELETE FROM records WHERE expiry <= ?", (time.time(),))
            op = "INSERT OR IGNORE" if once else "INSERT OR REPLACE"
            return bool(db.execute(op+" INTO records VALUES (?,?,?,?)",(pk,sk,pack(body),int(time.time())+days*86400)).rowcount)
    def rows(self, pk, prefix):
        with self.db() as db:
            rows = db.execute("SELECT body FROM records WHERE pk=? AND substr(sk,1,?)=? AND expiry>? ORDER BY sk",
                              (pk,len(prefix),prefix,time.time())).fetchall()
        return [json.loads(row[0]) for row in rows]
    def delete(self, pk, prefix=""):
        with self.db() as db:
            if prefix:
                return db.execute("DELETE FROM records WHERE pk=? AND substr(sk,1,?)=?", (pk,len(prefix),prefix)).rowcount
            return db.execute("DELETE FROM records WHERE pk=?", (pk,)).rowcount

class CloudStore:
    def __init__(self):
        import boto3
        self.table = boto3.resource("dynamodb").Table(os.environ["TABLE"])
    def get(self, pk, sk):
        item = self.table.get_item(Key=dict(pk=pk,sk=sk),ConsistentRead=True).get("Item")
        return json.loads(item["body"]) if item and item["expiry"]>time.time() else None
    def put(self, pk, sk, body, once=False, days=90):
        from botocore.exceptions import ClientError
        args = dict(Item=dict(pk=pk,sk=sk,body=pack(body),expiry=int(time.time())+days*86400))
        if once:
            args.update(ConditionExpression="attribute_not_exists(pk) OR expiry <= :now", ExpressionAttributeValues={":now":int(time.time())})
        try:
            self.table.put_item(**args)
            return True
        except ClientError as exc:
            if exc.response["Error"]["Code"]=="ConditionalCheckFailedException":
                return False
            raise
    def rows(self, pk, prefix):
        from boto3.dynamodb.conditions import Key
        cond = Key("pk").eq(pk)
        if prefix:
            cond &= Key("sk").begins_with(prefix)
        args = dict(KeyConditionExpression=cond,ConsistentRead=True)
        data = []
        while True:
            part = self.table.query(**args)
            data.extend(json.loads(i["body"]) for i in part["Items"] if i["expiry"]>time.time())
            if "LastEvaluatedKey" not in part:
                return data
            args["ExclusiveStartKey"] = part["LastEvaluatedKey"]
    def delete(self, pk, prefix=""):
        from boto3.dynamodb.conditions import Key
        cond = Key("pk").eq(pk)
        if prefix:
            cond &= Key("sk").begins_with(prefix)
        args = dict(KeyConditionExpression=cond,ProjectionExpression="pk,sk")
        count = 0
        while True:
            page = self.table.query(**args)
            with self.table.batch_writer() as batch:
                for item in page.get("Items", []):
                    batch.delete_item(Key={"pk":item["pk"],"sk":item["sk"]})
                    count += 1
            if "LastEvaluatedKey" not in page:
                return count
            args["ExclusiveStartKey"] = page["LastEvaluatedKey"]

