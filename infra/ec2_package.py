"""Build the TagMitra EC2 application archive and CloudFormation template."""
import json
from pathlib import Path
import zipfile

ROOT = Path(__file__).resolve().parents[1]
DIST = ROOT / "dist"


def sub(value):
    return {"Fn::Sub": value}


def attr(name, prop="Arn"):
    return {"Fn::GetAtt": [name, prop]}


def ref(name):
    return {"Ref": name}


def build_archive():
    target = DIST / "tagmitra-ec2-app.zip"
    target.parent.mkdir(exist_ok=True)
    files = []
    files += [path for path in (ROOT / "fleet").glob("*.py")]
    files += [ROOT / "console" / name for name in (
        "index.html", "tagmitra.css", "tagmitra-app.js", "config.js",
        "desk.js", "journey.js", "audit.js", "desk.css", "browser-audit.js")]
    files += [ROOT / "data" / name for name in ("netc_corridor.json", "toll_plazas.json", "national_toll_reference.json")]
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as bundle:
        for path in files:
            bundle.write(path, path.relative_to(ROOT).as_posix())
    return target


def build_template():
    user_data = r'''#!/bin/bash
set -euo pipefail
dnf install -y nginx python3 python3-pip unzip
if ! command -v amazon-cloudwatch-agent-ctl >/dev/null 2>&1; then
  dnf install -y amazon-cloudwatch-agent || true
fi
mkdir -p /opt/tagmitra /var/log/tagmitra
aws s3 cp "s3://${ArtifactBucket}/${ArtifactKey}" /tmp/tagmitra.zip
unzip -o /tmp/tagmitra.zip -d /opt/tagmitra
python3 -m venv /opt/tagmitra/venv
/opt/tagmitra/venv/bin/pip install --disable-pip-version-check boto3
id tagmitra >/dev/null 2>&1 || useradd --system --home /opt/tagmitra --shell /sbin/nologin tagmitra
chown -R tagmitra:tagmitra /opt/tagmitra /var/log/tagmitra
cat >/etc/tagmitra.env <<'ENVEOF'
TABLE=${AppTable}
INBOX=${EvidenceBucket}
SENDER=${EmailSender}
ROUTING=yes
TAGMITRA_PORT=8765
PYTHONDONTWRITEBYTECODE=1
ENVEOF
chmod 600 /etc/tagmitra.env
cat >/etc/systemd/system/tagmitra.service <<'SERVICEEOF'
[Unit]
Description=TagMitra FASTag reconciliation service
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
User=tagmitra
Group=tagmitra
WorkingDirectory=/opt/tagmitra
EnvironmentFile=/etc/tagmitra.env
ExecStart=/opt/tagmitra/venv/bin/python -u /opt/tagmitra/fleet/ec2_server.py
Restart=always
RestartSec=3
NoNewPrivileges=true
PrivateTmp=true
ProtectSystem=strict
ProtectHome=true
ReadWritePaths=/opt/tagmitra/.local /var/log/tagmitra
StandardOutput=append:/var/log/tagmitra/app.log
StandardError=append:/var/log/tagmitra/app.log

[Install]
WantedBy=multi-user.target
SERVICEEOF
cat >/etc/nginx/conf.d/tagmitra.conf <<'NGINXEOF'
map $http_x_origin_verify $tagmitra_origin {
    default 0;
    "${OriginToken}" 1;
}
server {
    listen 80 default_server;
    server_name _;
    client_max_body_size 6m;
    if ($tagmitra_origin = 0) { return 403; }
    location / {
        proxy_pass http://127.0.0.1:8765;
        proxy_http_version 1.1;
        proxy_set_header Host $host;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $http_cloudfront_forwarded_proto;
        proxy_read_timeout 90s;
    }
}
NGINXEOF
rm -f /etc/nginx/conf.d/default.conf
systemctl daemon-reload
systemctl enable --now tagmitra
nginx -t
systemctl enable --now nginx
if command -v amazon-cloudwatch-agent-ctl >/dev/null 2>&1; then
mkdir -p /opt/aws/amazon-cloudwatch-agent/etc
cat >/opt/aws/amazon-cloudwatch-agent/etc/amazon-cloudwatch-agent.json <<'CWEOF'
{
  "agent":{"metrics_collection_interval":60,"run_as_user":"root"},
  "logs":{"logs_collected":{"files":{"collect_list":[
    {"file_path":"/var/log/tagmitra/app.log","log_group_name":"${AppLogGroup}","log_stream_name":"application"},
    {"file_path":"/var/log/nginx/access.log","log_group_name":"${AppLogGroup}","log_stream_name":"nginx-access"},
    {"file_path":"/var/log/nginx/error.log","log_group_name":"${AppLogGroup}","log_stream_name":"nginx-error"}
  ]}}},
  "metrics":{"namespace":"TagMitra/EC2","metrics_collected":{"mem":{"measurement":["mem_used_percent"]},"disk":{"measurement":["used_percent"],"resources":["/"]}}}
}
CWEOF
amazon-cloudwatch-agent-ctl -a fetch-config -m ec2 -s -c file:/opt/aws/amazon-cloudwatch-agent/etc/amazon-cloudwatch-agent.json || true
fi
'''
    resources = {
        "AppTable": {
            "Type": "AWS::DynamoDB::Table",
            "Properties": {
                "BillingMode": "PAY_PER_REQUEST",
                "AttributeDefinitions": [{"AttributeName": key, "AttributeType": "S"} for key in ("pk", "sk")],
                "KeySchema": [{"AttributeName": "pk", "KeyType": "HASH"}, {"AttributeName": "sk", "KeyType": "RANGE"}],
                "PointInTimeRecoverySpecification": {"PointInTimeRecoveryEnabled": True},
                "TimeToLiveSpecification": {"AttributeName": "expiry", "Enabled": True},
                "SSESpecification": {"SSEEnabled": True}
            }
        },
        "EvidenceBucket": {
            "Type": "AWS::S3::Bucket",
            "Properties": {
                "PublicAccessBlockConfiguration": {key: True for key in ("BlockPublicAcls", "IgnorePublicAcls", "BlockPublicPolicy", "RestrictPublicBuckets")},
                "BucketEncryption": {"ServerSideEncryptionConfiguration": [{"ServerSideEncryptionByDefault": {"SSEAlgorithm": "AES256"}}]},
                "LifecycleConfiguration": {"Rules": [{"Id": "ExpirePrivateEvidence", "Status": "Enabled", "ExpirationInDays": 30}]},
                "VersioningConfiguration": {"Status": "Enabled"}
            },
            "DeletionPolicy": "Retain",
            "UpdateReplacePolicy": "Retain"
        },
        "AppLogGroup": {
            "Type": "AWS::Logs::LogGroup",
            "Properties": {"RetentionInDays": 7}
        },
        "InstanceRole": {
            "Type": "AWS::IAM::Role",
            "Properties": {
                "AssumeRolePolicyDocument": {"Version": "2012-10-17", "Statement": [{"Effect": "Allow", "Principal": {"Service": "ec2.amazonaws.com"}, "Action": "sts:AssumeRole"}]},
                "ManagedPolicyArns": [
                    "arn:aws:iam::aws:policy/AmazonSSMManagedInstanceCore",
                    "arn:aws:iam::aws:policy/CloudWatchAgentServerPolicy"
                ],
                "Policies": [{
                    "PolicyName": "TagMitraApplicationAccess",
                    "PolicyDocument": {"Version": "2012-10-17", "Statement": [
                        {"Effect": "Allow", "Action": ["dynamodb:GetItem", "dynamodb:PutItem", "dynamodb:Query"], "Resource": attr("AppTable")},
                        {"Effect": "Allow", "Action": "s3:GetObject", "Resource": sub("arn:${AWS::Partition}:s3:::${ArtifactBucket}/${ArtifactKey}")},
                        {"Effect": "Allow", "Action": "s3:ListBucket", "Resource": attr("EvidenceBucket")},
                        {"Effect": "Allow", "Action": ["s3:GetObject", "s3:PutObject"], "Resource": sub("${EvidenceBucket.Arn}/*")},
                        {"Effect": "Allow", "Action": "textract:DetectDocumentText", "Resource": "*"},
                        {"Effect": "Allow", "Action": "geo-routes:CalculateRoutes", "Resource": sub("arn:${AWS::Partition}:geo-routes:${AWS::Region}::provider/default")},
                        {"Effect": "Allow", "Action": "ses:SendEmail", "Resource": sub("arn:${AWS::Partition}:ses:${AWS::Region}:${AWS::AccountId}:identity/*")}
                    ]}
                }]
            }
        },
        "InstanceProfile": {
            "Type": "AWS::IAM::InstanceProfile",
            "Properties": {"Roles": [ref("InstanceRole")]}
        },
        "WebSecurityGroup": {
            "Type": "AWS::EC2::SecurityGroup",
            "Properties": {
                "GroupDescription": "TagMitra CloudFront origin",
                "SecurityGroupIngress": [{"IpProtocol": "tcp", "FromPort": 80, "ToPort": 80, "CidrIp": "0.0.0.0/0"}]
            }
        },
        "AppInstance": {
            "Type": "AWS::EC2::Instance",
            "Properties": {
                "ImageId": ref("LatestAmiId"),
                "InstanceType": ref("InstanceType"),
                "IamInstanceProfile": ref("InstanceProfile"),
                "SecurityGroupIds": [attr("WebSecurityGroup", "GroupId")],
                "MetadataOptions": {"HttpEndpoint": "enabled", "HttpTokens": "required", "HttpPutResponseHopLimit": 1},
                "BlockDeviceMappings": [{"DeviceName": "/dev/xvda", "Ebs": {"VolumeSize": 10, "VolumeType": "gp3", "Encrypted": True, "DeleteOnTermination": True}}],
                "UserData": {"Fn::Base64": {"Fn::Sub": user_data}},
                "Tags": [{"Key": "Name", "Value": sub("${AWS::StackName}-app")}]
            }
        },
        "StaticAddress": {
            "Type": "AWS::EC2::EIP",
            "Properties": {"Domain": "vpc"}
        },
        "AddressAssociation": {
            "Type": "AWS::EC2::EIPAssociation",
            "Properties": {"AllocationId": attr("StaticAddress", "AllocationId"), "InstanceId": ref("AppInstance")}
        },
        "Distribution": {
            "Type": "AWS::CloudFront::Distribution",
            "DependsOn": "AddressAssociation",
            "Properties": {"DistributionConfig": {
                "Enabled": True,
                "Comment": "TagMitra HTTPS application",
                "HttpVersion": "http2and3",
                "PriceClass": "PriceClass_100",
                "Origins": [{
                    "Id": "TagMitraEC2",
                    "DomainName": attr("AppInstance", "PublicDnsName"),
                    "OriginCustomHeaders": [{"HeaderName": "X-Origin-Verify", "HeaderValue": ref("OriginToken")}],
                    "CustomOriginConfig": {"OriginProtocolPolicy": "http-only", "HTTPPort": 80, "OriginReadTimeout": 60, "OriginKeepaliveTimeout": 5}
                }],
                "DefaultCacheBehavior": {
                    "TargetOriginId": "TagMitraEC2",
                    "ViewerProtocolPolicy": "redirect-to-https",
                    "AllowedMethods": ["GET", "HEAD", "OPTIONS", "PUT", "PATCH", "POST", "DELETE"],
                    "CachedMethods": ["GET", "HEAD"],
                    "Compress": True,
                    "CachePolicyId": "4135ea2d-6df8-44a3-9df3-4b5a84be39ad",
                    "OriginRequestPolicyId": "b689b0a8-53d0-40ab-baf2-68738e2966ac"
                },
                "ViewerCertificate": {"CloudFrontDefaultCertificate": True, "MinimumProtocolVersion": "TLSv1.2_2021"}
            }}
        }
    }
    template = {
        "AWSTemplateFormatVersion": "2010-09-09",
        "Description": "TagMitra EC2 application, private evidence, reconciliation and HTTPS delivery without Lambda.",
        "Parameters": {
            "ArtifactBucket": {"Type": "String", "Description": "Existing S3 bucket containing the TagMitra EC2 application archive."},
            "ArtifactKey": {"Type": "String", "Default": "tagmitra-ec2-app.zip"},
            "OriginToken": {"Type": "String", "NoEcho": True, "MinLength": 32, "Description": "Random 32+ character secret used only between CloudFront and Nginx."},
            "EmailSender": {"Type": "String", "Default": "", "Description": "Optional SES-verified sender in this region."},
            "InstanceType": {"Type": "String", "Default": "t3.micro", "AllowedValues": ["t3.micro", "t3.small"]},
            "LatestAmiId": {"Type": "AWS::SSM::Parameter::Value<AWS::EC2::Image::Id>", "Default": "/aws/service/ami-amazon-linux-latest/al2023-ami-kernel-default-x86_64"}
        },
        "Resources": resources,
        "Outputs": {
            "ApplicationURL": {"Value": sub("https://${Distribution.DomainName}")},
            "EvidenceBucket": {"Value": ref("EvidenceBucket")},
            "TableName": {"Value": ref("AppTable")},
            "InstanceId": {"Value": ref("AppInstance")},
            "CloudWatchLogGroup": {"Value": ref("AppLogGroup")}
        }
    }
    target = DIST / "tagmitra-ec2-stack.json"
    target.write_text(json.dumps(template, separators=(",", ":")), encoding="utf-8")
    return target


if __name__ == "__main__":
    for output in (build_archive(), build_template()):
        print(output, output.stat().st_size, "bytes")
