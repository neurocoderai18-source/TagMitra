"""CloudFormation custom resource that publishes the console to Amplify Hosting."""
import base64
import io
import json
import time
import urllib.request
import zipfile
import boto3

def handler(event, context):
    props = event["ResourceProperties"]
    physical = "ghost-console-"+props["AppId"]
    status,reason = "SUCCESS","Published"
    try:
        if event["RequestType"]!="Delete":
            app=boto3.client("amplify")
            args=dict(appId=props["AppId"],branchName="main")
            blob=io.BytesIO(base64.b64decode(WEB_BUNDLE))
            with zipfile.ZipFile(blob,"a",zipfile.ZIP_DEFLATED) as z:
                z.writestr("config.js","window.GHOST_API="+json.dumps(props["Api"])+";")
            job=app.create_deployment(**args)
            req=urllib.request.Request(job["zipUploadUrl"],data=blob.getvalue(),method="PUT")
            with urllib.request.urlopen(req,timeout=30): pass
            app.start_deployment(**args,jobId=job["jobId"])
            while context.get_remaining_time_in_millis()>25000:
                state=app.get_job(**args,jobId=job["jobId"])["job"]["summary"]["status"]
                if state=="SUCCEED": break
                if state in ("FAILED","CANCELLED"): raise RuntimeError("Amplify deployment "+state)
                time.sleep(5)
            else: raise RuntimeError("Amplify did not finish in time")
    except Exception as exc:
        status,reason="FAILED","Amplify publication failed ("+type(exc).__name__+")"
        print(reason)
    body=json.dumps(dict(Status=status,Reason=reason,PhysicalResourceId=physical,StackId=event["StackId"],
        RequestId=event["RequestId"],LogicalResourceId=event["LogicalResourceId"])).encode()
    req=urllib.request.Request(event["ResponseURL"],data=body,method="PUT",headers={"Content-Type":""})
    with urllib.request.urlopen(req,timeout=10): pass

