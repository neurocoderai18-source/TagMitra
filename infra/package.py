"""Build one self-contained CloudFormation template with no staging credentials."""
import base64
import hashlib
import io
import json
from pathlib import Path
import zipfile

ROOT=Path(__file__).resolve().parents[1]
def archive(paths):
    buf=io.BytesIO()
    with zipfile.ZipFile(buf,"w",zipfile.ZIP_DEFLATED) as z:
        for path in paths:
            info=zipfile.ZipInfo(path.name)
            z.writestr(info,path.read_bytes(),compress_type=zipfile.ZIP_DEFLATED)
    return base64.b64encode(buf.getvalue()).decode()

ref=lambda name:{"Ref":name}
attr=lambda name,prop="Arn":{"Fn::GetAtt":[name,prop]}
sub=lambda value:{"Fn::Sub":value}
R={}
def resource(name,kind,**props):
    R[name]={"Type":"AWS::"+kind,"Properties":props}
def allow(actions,targets):
    return {"Effect":"Allow","Action":actions.split(),"Resource":targets}
def role(name,principal,rules):
    resource(name,"IAM::Role",AssumeRolePolicyDocument={"Version":"2012-10-17","Statement":[{
        "Effect":"Allow","Principal":{"Service":principal},"Action":"sts:AssumeRole"}]},
        Policies=[{"PolicyName":"GhostTollAccess","PolicyDocument":{"Version":"2012-10-17","Statement":rules}}])
def logs(fn):
    return allow("logs:CreateLogStream logs:PutLogEvents",sub("arn:${AWS::Partition}:logs:${AWS::Region}:${AWS::AccountId}:log-group:/aws/lambda/${AWS::StackName}-"+fn+":*"))
def build():
    R.clear()
    source=archive([ROOT/"fleet"/(s+".py") for s in ("api","audit","cloud","evidence","geo","ocr","service","storage","trips")]+[ROOT/"data/netc_corridor.json",ROOT/"data/toll_plazas.json",ROOT/"data/national_toll_reference.json"])
    web=archive([ROOT/"console"/f for f in ("index.html","desk.js","journey.js","audit.js","desk.css")])
    loader=("import base64,io,sys,tempfile,zipfile\npath=tempfile.mkdtemp()\nwith zipfile.ZipFile(io.BytesIO(base64.b64decode('"+source+"'))) as z: z.extractall(path)\nsys.path.insert(0,path)\nfrom cloud import api,work,sync\n")
    webhost="WEB_BUNDLE='"+web+"'\n"+(ROOT/"infra/webhost.py").read_text(encoding="utf-8")
    resource("Table","DynamoDB::Table",BillingMode="PAY_PER_REQUEST",
        AttributeDefinitions=[{"AttributeName":s,"AttributeType":"S"} for s in ("pk","sk")],
        KeySchema=[{"AttributeName":"pk","KeyType":"HASH"},{"AttributeName":"sk","KeyType":"RANGE"}],
        TimeToLiveSpecification={"AttributeName":"expiry","Enabled":True})
    resource("Inbox","S3::Bucket",PublicAccessBlockConfiguration={k:True for k in ("BlockPublicAcls","IgnorePublicAcls","BlockPublicPolicy","RestrictPublicBuckets")},
        BucketEncryption={"ServerSideEncryptionConfiguration":[{"ServerSideEncryptionByDefault":{"SSEAlgorithm":"AES256"}}]},
        LifecycleConfiguration={"Rules":[{"Id":"ExpireExports","Status":"Enabled","ExpirationInDays":30}]})
    for q,fifo in (("Queue",True),("Delay",False)):
        opt={"FifoQueue":True} if fifo else {}
        resource(q+"Dead","SQS::Queue",MessageRetentionPeriod=1209600,**opt)
        resource(q,"SQS::Queue",VisibilityTimeout=360,RedrivePolicy={"deadLetterTargetArn":attr(q+"Dead"),"maxReceiveCount":4},**opt)
    url=attr("WebUrl","FunctionUrl")
    callback=attr("WebUrl","FunctionUrl")
    resource("Pool","Cognito::UserPool",UserPoolName=sub("${AWS::StackName}-operators"),UsernameAttributes=["email"],
        AutoVerifiedAttributes=["email"],AdminCreateUserConfig={"AllowAdminCreateUserOnly":False},UserPoolTier="LITE")
    resource("Login","Cognito::UserPoolDomain",Domain=sub("${AWS::StackName}-${AWS::AccountId}-${AWS::Region}"),UserPoolId=ref("Pool"))
    resource("Client","Cognito::UserPoolClient",UserPoolId=ref("Pool"),ClientName="FleetConsole",GenerateSecret=False,
        SupportedIdentityProviders=["COGNITO"],AllowedOAuthFlowsUserPoolClient=True,AllowedOAuthFlows=["code"],
        AllowedOAuthScopes=["openid","email"],CallbackURLs=[callback],LogoutURLs=[callback])
    domain=sub("https://${Login}.auth.${AWS::Region}.amazoncognito.com")
    resource("Api","ApiGatewayV2::Api",Name=sub("${AWS::StackName}-api"),ProtocolType="HTTP",
        CorsConfiguration={"AllowOrigins":["*"],"AllowHeaders":["authorization","content-type"],"AllowMethods":["GET","POST","DELETE"],"MaxAge":300})
    apiurl=attr("Api","ApiEndpoint")
    resource("Stage","ApiGatewayV2::Stage",StageName="$default",ApiId=ref("Api"),AutoDeploy=True,
        DefaultRouteSettings={"ThrottlingBurstLimit":20,"ThrottlingRateLimit":6})
    resource("Auth","ApiGatewayV2::Authorizer",ApiId=ref("Api"),Name="FleetIdentity",AuthorizerType="JWT",
        IdentitySource=["$request.header.Authorization"],JwtConfiguration={"Audience":[ref("Client")],"Issuer":sub("https://cognito-idp.${AWS::Region}.${AWS::URLSuffix}/${Pool}")})
    database=allow("dynamodb:GetItem dynamodb:PutItem dynamodb:Query",attr("Table"))
    send=allow("sqs:SendMessage",[attr("Queue"),attr("Delay")])
    role("ApiRole","lambda.amazonaws.com",[logs("ApiFn"),database,send,allow("textract:DetectDocumentText","*"),
        allow("s3:PutObject",sub("${Inbox.Arn}/evidence/*"))])
    role("WorkRole","lambda.amazonaws.com",[logs("WorkFn"),database,send,
        allow("sqs:ReceiveMessage sqs:DeleteMessage sqs:GetQueueAttributes",[attr("Queue"),attr("Delay")]),
        allow("geo-routes:CalculateRoutes",sub("arn:${AWS::Partition}:geo-routes:${AWS::Region}::provider/default")),
        allow("ses:SendEmail",sub("arn:${AWS::Partition}:ses:${AWS::Region}:${AWS::AccountId}:identity/*"))])
    role("SyncRole","lambda.amazonaws.com",[logs("SyncFn"),database,send,allow("s3:ListBucket",attr("Inbox")),
        allow("s3:GetObject",sub("${Inbox.Arn}/feeds/*"))])
    role("WebRole","lambda.amazonaws.com",[logs("WebFn")])
    env=dict(TABLE=ref("Table"),QUEUE=ref("Queue"),DELAY=ref("Delay"),INBOX=ref("Inbox"),DELAY_ARN=attr("Delay"),
             LOGIN_DOMAIN=domain,CLIENT=ref("Client"),SENDER=ref("EmailSender"),ROUTING="yes")
    for name,policy,handler,timeout in (("ApiFn","ApiRole","api",20),("WorkFn","WorkRole","work",60),
                                         ("SyncFn","SyncRole","sync",120)):
        fn=sub("${AWS::StackName}-"+name)
        resource(name+"Log","Logs::LogGroup",LogGroupName=sub("/aws/lambda/${AWS::StackName}-"+name),RetentionInDays=7)
        code={"ZipFile":{"Fn::FindInMap":["Code","Fleet","Loader"]}}
        variables={"ApiFn":("TABLE","QUEUE","DELAY","INBOX","LOGIN_DOMAIN","CLIENT","SENDER"),
                   "WorkFn":("TABLE","QUEUE","DELAY_ARN","SENDER","ROUTING"),
                   "SyncFn":("TABLE","INBOX","QUEUE","DELAY")}
        opts={"Environment":{"Variables":{k:env[k] for k in variables[name]}}}
        resource(name,"Lambda::Function",FunctionName=fn,Handler="index."+handler,Runtime="python3.12",Timeout=timeout,
                 MemorySize=256,Role=attr(policy),Code=code,**opts)
        R[name]["DependsOn"]=name+"Log"
    resource("WebFnLog","Logs::LogGroup",LogGroupName=sub("/aws/lambda/${AWS::StackName}-WebFn"),RetentionInDays=7)
    resource("WebFn","Lambda::Function",FunctionName=sub("${AWS::StackName}-WebFn"),Handler="index.handler",Runtime="python3.12",
        Timeout=20,MemorySize=256,Role=attr("WebRole"),Code={"ZipFile":webhost},Environment={"Variables":{"API_URL":apiurl}})
    R["WebFn"]["DependsOn"]="WebFnLog"
    resource("WebUrl","Lambda::Url",TargetFunctionArn=attr("WebFn"),AuthType="NONE",InvokeMode="BUFFERED")
    resource("WebPublicInvoke","Lambda::Permission",Action="lambda:InvokeFunctionUrl",FunctionName=ref("WebFn"),Principal="*",FunctionUrlAuthType="NONE")
    resource("ApiInvoke","Lambda::Permission",Action="lambda:InvokeFunction",FunctionName=ref("ApiFn"),Principal="apigateway.amazonaws.com",
        SourceArn=sub("arn:${AWS::Partition}:execute-api:${AWS::Region}:${AWS::AccountId}:${Api}/*"))
    resource("Integration","ApiGatewayV2::Integration",ApiId=ref("Api"),IntegrationType="AWS_PROXY",IntegrationUri=attr("ApiFn"),PayloadFormatVersion="2.0")
    for i,path in enumerate(["GET /config","GET /demo","POST /demo","POST /feeds/{fleet}/{source}","GET /audit/demo","GET /fleet","POST /connection","DELETE /connection","POST /alerts","DELETE /alerts","POST /vehicles","POST /trips","DELETE /trips","POST /fixes","GET /audits","POST /audits","POST /ocr"]):
        opts={"AuthorizationType":"JWT","AuthorizerId":ref("Auth")} if i>=5 else {}
        resource("Route"+str(i),"ApiGatewayV2::Route",ApiId=ref("Api"),RouteKey=path,Target=sub("integrations/${Integration}"),**opts)
    for name in ("Delay","Queue"):
        resource(name+"Mapping","Lambda::EventSourceMapping",EventSourceArn=attr(name),FunctionName=ref("WorkFn"),BatchSize=1)
        resource(name+"Alarm","CloudWatch::Alarm",MetricName="ApproximateNumberOfMessagesVisible",Namespace="AWS/SQS",
            Dimensions=[{"Name":"QueueName","Value":attr(name+"Dead","QueueName")}],EvaluationPeriods=1,Period=300,
            Statistic="Maximum",Threshold=1,ComparisonOperator="GreaterThanOrEqualToThreshold",TreatMissingData="notBreaching")
    role("ScheduleRole","scheduler.amazonaws.com",[allow("lambda:InvokeFunction",attr("SyncFn"))])
    resource("Schedule","Scheduler::Schedule",FlexibleTimeWindow={"Mode":"OFF"},ScheduleExpression="rate(15 minutes)",
        Target={"Arn":attr("SyncFn"),"RoleArn":attr("ScheduleRole"),"Input":"{}","RetryPolicy":{"MaximumRetryAttempts":2,"MaximumEventAgeInSeconds":300}})
    return dict(AWSTemplateFormatVersion="2010-09-09",Description="Ghost Toll fleet reconciliation and public sample console",
        Parameters={"EmailSender":{"Type":"String","Default":"","Description":"Optional SES-verified sender in this region."}},
        Mappings={"Code":{"Fleet":{"Loader":loader}}},Resources=R,Outputs={k:{"Value":v} for k,v in
            dict(ConsoleURL=url,ApiURL=apiurl,InboxBucket=ref("Inbox"),OperatorPool=ref("Pool")).items()})

if __name__=="__main__":
    dest=ROOT/"dist"/"ghost-toll-stack.json"
    dest.parent.mkdir(exist_ok=True)
    dest.write_text(json.dumps(build(),separators=(",",":")),encoding="utf-8")
    print(dest, dest.stat().st_size,"bytes")

