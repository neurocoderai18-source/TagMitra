"""Offline release gate: run this immediately before uploading the stack."""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "fleet"))
from audit import analyze, demo_rows  # noqa: E402


def require(value, message):
    if not value:
        raise SystemExit("Preflight failed: " + message)


def main():
    template_path = ROOT / "dist" / "ghost-toll-stack.json"
    require(template_path.exists(), "run python infra/package.py first.")
    template = json.loads(template_path.read_text(encoding="utf-8"))
    resources = template.get("Resources", {})
    types = {resource["Type"] for resource in resources.values()}
    for expected in ("AWS::Lambda::Url", "AWS::Cognito::UserPool", "AWS::ApiGatewayV2::Api",
                     "AWS::DynamoDB::Table", "AWS::S3::Bucket", "AWS::SQS::Queue",
                     "AWS::Scheduler::Schedule", "AWS::Lambda::Function"):
        require(expected in types, "missing " + expected)
    routes = {resource["Properties"].get("RouteKey") for resource in resources.values()
              if resource["Type"] == "AWS::ApiGatewayV2::Route"}
    for expected in ("GET /audit/demo", "POST /audits", "POST /ocr", "POST /feeds/{fleet}/{source}"):
        require(expected in routes, "missing API route " + expected)
    report = analyze(demo_rows())
    require(report["summary"]["findings"] == 5, "five-check demo did not return five findings")
    require(len(report["plazas"]) >= 1700, "national toll reference is unexpectedly incomplete")
    print("Preflight passed")
    print("Template:", template_path)
    print("Resources:", len(resources), "| API routes:", len(routes))
    print("Reference plazas:", len(report["plazas"]), "| synthetic findings:", report["summary"]["findings"])
    print("Next action: upload the template in CloudFormation Sydney (ap-southeast-2).")


if __name__ == "__main__":
    main()
