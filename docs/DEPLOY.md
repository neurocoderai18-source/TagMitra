# Publish Ghost Toll on AWS

Use the existing Free plan. Build the template from this checkout with `python infra/package.py`. The output is `dist/ghost-toll-stack.json`. Its embedded backend and website allow a single stack deployment without a Git host, local AWS credentials, or a public staging bucket.

Before opening AWS, run `python infra/preflight.py`. It validates the generated stack, expected services/routes, national reference size and the five-category synthetic audit without touching your AWS account.

1. Open CloudFormation in **Asia Pacific (Mumbai)** and choose Create stack with new resources. Upload the generated JSON template.
2. Use `ghost-toll` as the stack name. Leave EmailSender empty unless the address is already verified in SES in this region. Leave the rollback default in place.
3. Review the resources and acknowledge creation of application IAM roles. Create the stack. The output ConsoleURL becomes available when the stack reaches CREATE_COMPLETE. If AWS redirects to account setup, check the account activation email or AWS Account Support. The console home showing credits alone cannot verify service activation.
4. Open ConsoleURL in a private browser window. Confirm two toll debits, one case and two revisions after the late tracker fix. Download the evidence. Then choose **Audit a statement → Open 5-type synthetic audit**: it should show five distinct review categories, the national reference-dot map and a generated review packet. Check the networking tools show successful calls to the stack's ApiURL. Open the same URL on another device.
5. After a scheduled run, open Data sources and sync health and check its timestamp. Look for scheduled_sync in SyncFn logs and checked_through in WorkFn logs. Check dead-letter alarms and the Free plan's remaining credit balance. The scheduler runs 96 times per day before any retries. Public readers poll during the sample. API throttling, a shared short replay window, expiring records, route caching and seven-day logs limit resource use. Actual credit use depends on traffic.
6. Open **Sign in / create account**, use a mailbox you control, complete Cognito verification, and follow [private onboarding](FEEDS.md). Grant and then stop GPS on a real supported device. Verify the issuer handoff and confirm another account cannot see the first account’s records. To validate optional mail delivery in the SES sandbox, verify both sender and recipient.
7. Keep the stack active through 17 December 2026. Update the same stack to revise the console. Save its public URL in the submission checklist.

For an authenticated AWS CLI shell, set GHOST_TEMPLATE_BUCKET to a private S3 staging bucket you control in Mumbai. The console upload in step 1 handles staging for you.

```sh
aws cloudformation deploy --region ap-south-1 --stack-name ghost-toll --template-file dist/ghost-toll-stack.json --s3-bucket "$GHOST_TEMPLATE_BUCKET" --capabilities CAPABILITY_IAM
aws cloudformation describe-stacks --region ap-south-1 --stack-name ghost-toll --query 'Stacks[0].Outputs'
```

The stack provisions a private S3 inbox, DynamoDB, two processing queues and their dead-letter queues, Lambda, Cognito, API Gateway, Amplify Hosting, EventBridge Scheduler, CloudWatch logs and alarms. The worker calls Amazon Location for route context and optionally SES for verified exception email. Routing failure preserves the straight-line check. Login details and feed keys belong in the operator's own systems.

If a resource fails, inspect the first CREATE_FAILED event in CloudFormation. In particular, Amplify must accept a manual deployment in the chosen region and the account must have active service access. The local emulator tests cannot validate those conditions.
