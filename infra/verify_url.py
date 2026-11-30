"""Exercise the public sample at a local preview or a deployed Amplify URL."""
import argparse
import json
import re
import time
from urllib.parse import urljoin, urlsplit
from urllib.request import Request, urlopen


def verify(site, local=False):
    site = site.rstrip("/") + "/"
    if not local and urlsplit(site).scheme != "https":
        raise ValueError("Pass the HTTPS deployment URL.")
    def fetch(url, method="GET"):
        with urlopen(Request(url, method=method), timeout=12) as response:
            return response.read().decode("utf-8")

    if "Crossing review" not in fetch(site):
        raise RuntimeError("The site did not serve the fleet console.")
    js = fetch(urljoin(site, "config.js"))
    match = re.fullmatch(r'\s*window\.GHOST_API\s*=\s*("(?:[^"\\]|\\.)*")\s*;?\s*',js)
    if not match:
        raise RuntimeError("Missing public API configuration.")
    api = urljoin(site,json.loads(match[1])).rstrip("/")
    config = json.loads(fetch(api+"/config"))
    expected = "local" if local else "aws"
    if config.get("mode") != expected:
        raise RuntimeError("Expected "+expected+" mode.")
    run = json.loads(fetch(api+"/demo","POST"))["run"]
    deadline = time.monotonic()+90
    while time.monotonic()<deadline:
        snapshot = json.loads(fetch(api+"/demo?run="+run))
        if snapshot["cases"]:
            case = snapshot["cases"][0]
            decision = case["decision"]
            if decision["status"]=="review_charge":
                history = [item["status"] for item in case["history"]]
                if history != ["awaiting_gps","review_charge"] or decision["flagged"]!="FT-7042":
                    raise RuntimeError("Unexpected attribution or case history.")
                if len(decision["fixes"])!=1 or snapshot["vehicles"][0]["events"]!=3:
                    raise RuntimeError("Expected two distinct charges and one tracker fix.")
                return dict(mode=expected,url=site,run=run,case=decision["id"],
                            revisions=history,flagged=decision["flagged"],checked=snapshot["health"]["checked"])
        time.sleep(2)
    raise RuntimeError("The case did not receive its delayed evidence within 90 seconds.")

if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("url")
    parser.add_argument("--local",action="store_true")
    args=parser.parse_args()
    print(json.dumps(verify(args.url,args.local),indent=2))
