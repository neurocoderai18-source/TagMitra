# Connect a fleet

1. Choose **Sign in / create account** on the Amplify site. Create an account on the Cognito page, verify the email and sign in. Each account has a private workspace. The public example runs with synthetic data. On localhost, create a separate local username and password.
2. Choose **Add vehicle** and save the vehicle ID used by the provider plus its FASTag issuer. Choose **Connect toll source → Create feed key**. Copy the endpoint and header into the authorised provider system. The key is displayed once. Rotating or disconnecting it revokes webhook access. Disable the corresponding provider export to stop future S3 writes.
3. Map both sources to the same vehicle identifier. Ask the issuer or fleet software to export the original crossing time with an explicit offset and the stable transaction ID. A posting or notification timestamp is insufficient. Include prior records to backfill earlier trips. No driver interaction is needed after setup. A provider that cannot supply an authorised export will need a separate integration.

## Transaction webhook

Send a JSON object or a batch of up to 50 events to the generated HTTPS endpoint with method POST, Content-Type application/json, and X-Feed-Key. A 202 response means queued. Retry transient failures with the same transaction ID. Use paise as an integer. Accepted plaza codes are in data/netc_corridor.json. Unknown codes are rejected for mapping.

```json
{"kind":"toll","id":"issuer-7041","vehicle":"tracker-007","plaza":"540003","paise":19000,"time":"2026-11-24T09:12:00+05:30"}
```

## Tracker

For an optional phone source, select the vehicle and choose **Set up trip GPS** while parked. The phone must travel in the vehicle. The browser requests permission for the trip. With the page visible, it sends at most one accurate reading every 15 seconds within two kilometres of a covered plaza. The API rechecks the radius, accuracy, trip times and ownership. Other coordinates stay on the device. Recent unsent fixes retry from memory while the trip remains open. Stopping, hiding the page or signing out ends sharing and clears the buffer. Trips expire after two hours or at sign-in expiry, whichever occurs first. A linked vehicle tracker provides unattended coverage while the phone is closed. Denying phone access still leaves toll reconciliation available.

For a Traccar server, use the generated /traccar endpoint as forward.url, set forward.type to json, use the shown X-Feed-Key header as forward.header, and enable forward.retry.enable. Match the vehicle ID above to device.uniqueId. The adapter uses position.id, fixTime, valid, latitude, longitude and accuracy. Fixes with unknown accuracy carry no attribution weight. The generic events endpoint also accepts this shape:

```json
{"kind":"gps","id":"fix-711","vehicle":"tracker-007","time":"2026-11-24T09:12:10+05:30","lat":18.8011,"lon":73.2854,"accuracy":12}
```

## Scheduled exports

An authorised source with S3 PutObject permission scoped to its own feeds/<operator-sub>/ prefix can automatically deliver .json arrays or .csv toll files. CSV columns are kind,id,vehicle,time,plaza,paise. Use a separate filename per export, up to 100 KB and 200 rows. EventBridge Scheduler invokes the importer every 15 minutes. It checks the file version, validates all rows, queues valid records, and records rejected files in the sync count. Correct a rejected export and deliver it with a new version. Backfills reconcile using crossing times. The stack does not grant access to an issuer, NPCI system or tracker account.

## Retention

Private evidence and revisions have a 90-day storage window from receipt. Sample runs expire after one day. S3 expires delivered exports after 30 days. Identity owners can disconnect the feed in the console. Only enabled, verified operator mailboxes are eligible for optional SES alerts. Check the WorkFn logs for email_unconfirmed if a sender lacks SES verification. A reserved delivery with uncertain acceptance is suppressed on retry.

