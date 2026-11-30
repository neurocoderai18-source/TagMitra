"""Generate the tiny AWS-only infrastructure stack for the static fallback."""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main():
    template = {
        "AWSTemplateFormatVersion": "2010-09-09",
        "Description": "Ghost Toll public synthetic demonstration hosted on Amazon S3.",
        "Resources": {
            "PublicDemoBucket": {
                "Type": "AWS::S3::Bucket",
                "Properties": {
                    "WebsiteConfiguration": {"IndexDocument": "index.html", "ErrorDocument": "index.html"},
                    "PublicAccessBlockConfiguration": {
                        "BlockPublicAcls": False, "IgnorePublicAcls": False,
                        "BlockPublicPolicy": False, "RestrictPublicBuckets": False,
                    },
                    "BucketEncryption": {"ServerSideEncryptionConfiguration": [{"ServerSideEncryptionByDefault": {"SSEAlgorithm": "AES256"}}]},
                },
            },
            "PublicDemoReadPolicy": {
                "Type": "AWS::S3::BucketPolicy",
                "Properties": {
                    "Bucket": {"Ref": "PublicDemoBucket"},
                    "PolicyDocument": {"Version": "2012-10-17", "Statement": [{
                        "Effect": "Allow", "Principal": "*", "Action": "s3:GetObject",
                        "Resource": {"Fn::Sub": "${PublicDemoBucket.Arn}/*"},
                    }]},
                },
            },
        },
        "Outputs": {
            "BucketName": {"Value": {"Ref": "PublicDemoBucket"}},
            "ConsoleHTTPSURL": {"Value": {"Fn::Sub": "https://${PublicDemoBucket}.s3.${AWS::Region}.${AWS::URLSuffix}/index.html"}},
            "WebsiteURL": {"Value": {"Fn::Sub": "http://${PublicDemoBucket}.s3-website-${AWS::Region}.${AWS::URLSuffix}"}},
        },
    }
    target = ROOT / "dist" / "ghost-toll-s3-demo-stack.json"
    target.write_text(json.dumps(template, separators=(",", ":")), encoding="utf-8")
    print(target)


if __name__ == "__main__":
    main()
