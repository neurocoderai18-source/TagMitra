"""Lambda entry points. One FIFO group per fleet serializes case revisions."""
import base64
import csv
import hashlib
import io
import json
import os
import secrets
from datetime import datetime, timezone

import boto3
from api import dispatch
from evidence import ident, normalize
from ocr import document_bytes, extract
from service import now, reconcile, start_demo
from storage import CloudStore, pack

store = CloudStore()
queue = boto3.client("sqs")

def enqueue(fleet, events, delay=0):
    message = dict(fleet=fleet,events=events,received=now())
    if delay:
        queue.send_message(QueueUrl=os.environ["DELAY"],DelaySeconds=delay,MessageBody=pack(message))
    else:
        forward(message)

def forward(message):
    fleet = message["fleet"]
    queue.send_message(QueueUrl=os.environ["QUEUE"],MessageBody=pack(message),
                       MessageGroupId=hashlib.sha256(fleet.encode()).hexdigest(),
                       MessageDeduplicationId=hashlib.sha256(pack(message).encode()).hexdigest())

def api(event, context):
    ctx = event["requestContext"]
    headers = {k.lower():v for k,v in event.get("headers",{}).items()}
    claims = ctx.get("authorizer",{}).get("jwt",{}).get("claims",{})
    config = dict(mode="aws",domain=os.environ["LOGIN_DOMAIN"],client=os.environ["CLIENT"],
                  emailEnabled=bool(os.getenv("SENDER")),bucket=os.environ["INBOX"])
    raw = event.get("body") or ""
    try:
        if len(raw)>7000000:
            raise ValueError("Request exceeds the 5 MB statement-image limit.")
        if event.get("isBase64Encoded"):
            raw = base64.b64decode(raw,validate=True)
        body = json.loads(raw) if raw else {}
        if event["rawPath"] == "/ocr" and ctx["http"]["method"] == "POST":
            if claims.get("token_use") != "id":
                status, result = 403, {"error":"Sign in to process a private statement image."}
            else:
                raw_document, content_type, extension = document_bytes(body.get("image"))
                account = ident(claims["sub"])
                # Screenshot evidence is retained in the account's private,
                # encrypted inbox for the same 30-day lifecycle as exports.
                key = "evidence/" + account + "/" + secrets.token_urlsafe(16) + "." + extension
                s3 = boto3.client("s3")
                s3.put_object(Bucket=os.environ["INBOX"],Key=key,Body=raw_document,ContentType=content_type,
                              ServerSideEncryption="AES256",Metadata={"owner":account,"purpose":"statement-ocr"})
                status, result = 200, extract(boto3.client("textract"), {"S3Object":{"Bucket":os.environ["INBOX"],"Name":key}})
                result["evidence"] = {"stored":True,"retentionDays":30,"format":content_type}
        else:
            status, result = dispatch(store,enqueue,event["rawPath"],ctx["http"]["method"],
                                      event.get("queryStringParameters") or {},headers,body,claims,config)
    except (ValueError,UnicodeError) as exc:
        status,result=400,{"error":str(exc)}
    return dict(statusCode=status,headers={"content-type":"application/json","cache-control":"no-store"},body=pack(result))

def send_alert(fleet, case):
    if fleet.startswith("demo/") or not os.getenv("SENDER"):
        return
    email = (store.get(fleet,"alerts") or {}).get("email")
    if not email:
        return
    # Reserve delivery first: ambiguous SES timeouts must not trigger a second email.
    duplicate = case["status"]=="duplicate_review"
    key = "mail/"+case["id"]+"/"+("possible-duplicate" if duplicate else case["flagged"])
    if not store.put(fleet,key,{"state":"reserved"},once=True):
        return
    text = ("Two FASTag debits may be duplicates." if duplicate else "Ghost Toll flagged transaction "+case["flagged"]+" for review.")
    text += " Open your private fleet console to inspect the evidence."
    try:
        boto3.client("ses").send_email(Source=os.environ["SENDER"],Destination={"ToAddresses":[email]},
            Message={"Subject":{"Data":"Ghost Toll | Charge needs review"},"Body":{"Text":{"Data":text}}})
        store.put(fleet,key,{"state":"accepted","at":now()})
    except Exception as exc:
        store.put(fleet,key,{"state":"unconfirmed","at":now()})
        print("email_unconfirmed",type(exc).__name__)

def work(event,context):
    for record in event["Records"]:
        msg = json.loads(record["body"])
        if record["eventSourceARN"]==os.environ["DELAY_ARN"]:
            # The delayed sample becomes available to the fleet at relay time.
            # SQS preserves the first receipt timestamp across retries.
            receipt_ms = int(record["attributes"]["ApproximateFirstReceiveTimestamp"])
            msg["received"] = datetime.fromtimestamp(receipt_ms/1000, timezone.utc).isoformat(timespec="milliseconds")
            forward(msg)
        else:
            for row in msg["events"]:
                reconcile(store,msg["fleet"],row,msg["received"],send_alert)

def sync(event,context):
    s3 = boto3.client("s3")
    bucket = os.environ["INBOX"]
    count = rejected = 0
    for page in s3.get_paginator("list_objects_v2").paginate(Bucket=bucket,Prefix="feeds/"):
        for obj in page.get("Contents",[]):
            key = obj["Key"]
            parts = key.split("/")
            if len(parts)!=3 or not key.endswith((".json",".csv")):
                continue
            version = hashlib.sha256((key+obj["ETag"]).encode()).hexdigest()
            if store.get("inbox",version):
                continue
            try:
                fleet = "operator/"+ident(parts[1])
                if not (store.get(fleet,"connector") or {}).get("hash"):
                    continue
                if obj["Size"]>100000:
                    raise ValueError("Feed file exceeds 100 KB.")
                raw = s3.get_object(Bucket=bucket,Key=key,IfMatch=obj["ETag"])["Body"].read().decode("utf-8-sig")
                if key.endswith(".csv"):
                    rows = list(csv.DictReader(io.StringIO(raw)))
                    for row in rows:
                        row["paise"] = int(row["paise"])
                else:
                    rows = json.loads(raw)
                if not isinstance(rows,list) or not 1<=len(rows)<=200:
                    raise ValueError("Expected 1–200 records.")
                events = [normalize(r) for r in rows]
                for i in range(0,len(events),50):
                    enqueue(fleet,events[i:i+50])
                count += len(events)
                store.put("inbox",version,{"accepted":len(events)})
            except (ValueError,KeyError,TypeError):
                rejected += 1
                store.put("inbox",version,{"invalid":True})
                print("feed_file_rejected")
    slot = start_demo(store,enqueue)
    result = dict(at=now(),run=slot,accepted=count,rejected=rejected)
    store.put("system","scheduled",result)
    print("scheduled_sync",pack(result))
    return result

