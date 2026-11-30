# TagMitra EC2 deployment

This deployment runs the complete prototype without Lambda or API Gateway. EC2 serves the HTTPS application through CloudFront and runs the API, reconciliation worker and scheduled importer. DynamoDB stores private account state and case history. S3 stores encrypted evidence and provider exports. Textract, Amazon Location, SES and CloudWatch are called directly through the instance role.

## Files

- Application archive: `dist/tagmitra-ec2-app.zip`
- CloudFormation template: `dist/tagmitra-ec2-stack.json`

Rebuild both files after a source change:

```powershell
.\.tools\Scripts\python.exe -X utf8 infra\ec2_package.py
```

## Deploy

1. Use the AWS Region assigned to the project. Create a private general-purpose S3 bucket in that Region. Keep **Block all public access** enabled.
2. Upload `dist/tagmitra-ec2-app.zip` to the root of that bucket. Copy the bucket name.
3. Open CloudFormation and choose **Create stack → With new resources → Upload a template file**. Upload `dist/tagmitra-ec2-stack.json`.
4. Use stack name `tagmitra-ec2` and enter:
   - **ArtifactBucket:** the private bucket created in step 1
   - **ArtifactKey:** `tagmitra-ec2-app.zip`
   - **OriginToken:** a new random value containing at least 32 characters. Keep it private.
   - **EmailSender:** leave blank unless the address is already verified in SES in this Region
   - **InstanceType:** `t3.micro`
5. Keep rollback enabled. Acknowledge that CloudFormation may create IAM resources, then submit.
6. Wait for `CREATE_COMPLETE`. EC2 bootstrap and CloudFront propagation can take another 10–20 minutes.
7. Open **Outputs → ApplicationURL**. This is the public HTTPS submission URL.

No SSH key or inbound SSH rule is created. If diagnostics are required, open **EC2 → Instance → Connect → Session Manager**. Useful commands are:

```text
sudo systemctl status tagmitra
sudo tail -n 100 /var/log/tagmitra/app.log
sudo tail -n 100 /var/log/cloud-init-output.log
```

## Verify

1. Open the CloudFront `ApplicationURL` in a private browser window.
2. Choose **Sign in / create account**, create an account and sign in.
3. Add vehicle `MH02AB1234` and select an issuer.
4. Choose **Load sample provider activity**. The two toll records arrive first. The case must initially wait for location evidence.
5. After about six seconds, the tracker record must revise the same case and identify the Talegaon debit for review.
6. Download the evidence, open the complaint preparation view, sign out, and sign in again. The vehicle and case history must remain available from DynamoDB.
7. Upload a CSV/JSON statement. For Textract verification, upload a supported statement image after signing in.
8. Open CloudWatch and confirm the application, Nginx access and Nginx error log streams exist.

## Operational safeguards

- CloudFront supplies HTTPS, required for browser GPS.
- Direct EC2-origin requests are rejected unless they contain the private CloudFront origin header.
- The instance has no SSH ingress and uses IMDSv2.
- S3 public access is blocked, encryption and versioning are enabled, and evidence expires after 30 days.
- DynamoDB encryption and TTL are enabled. Private application records expire according to the application retention rules.
- Passwords are processed with `scrypt`; only salted password hashes are stored.
- Five authentication attempts are allowed per source address in a rolling five-minute window.
- The instance role contains application permissions; no AWS access keys are stored on the server.

Create an AWS Budget alert before deployment. EC2, a public IPv4 address, CloudFront, DynamoDB, S3, Textract and related data transfer can consume AWS credits and may create charges if credits or free allowances are exhausted.

## Integration boundary

The provider webhook and scheduled S3 export paths are operational, but a real bank, NPCI or FASTag issuer must authorise and deliver its records. The application does not obtain private FASTag history from a vehicle number alone. Phone GPS is collected only during a user-started trip and only precise fixes near supported toll plazas are accepted.
