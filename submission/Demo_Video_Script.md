# Ghost Toll | 3-minute demo narration

## 0:00–0:25 | Hook

“A ₹235 FASTag debit looks ordinary. But what if your car would have needed to travel across India in five minutes to make it? The dispute channel exists. The problem is that nobody audits every charge. Ghost Toll does the first review.”

## 0:25–0:55 | Historical audit

Open **Audit a statement → Open 5-type synthetic audit**.

“This is a clearly-labelled synthetic FASTag history. Ghost Toll maps it against 1,712 public toll references and finds five different patterns—not just one impossible-speed trick.”

Show the map and the five cards. Say: “The map’s red points are review candidates. Green points are the rest of the statement.”

## 0:55–1:45 | Evidence cards

Open **Impossible journey**.

“Kherki Daula to Krishnagiri in five minutes requires a minimum 21,216 km/h. This is not a legal verdict; it is a concrete later debit to verify.”

Briefly point to the next three cards:

“Here, Paranur is charged twice in six seconds. Here, a car profile was charged the bus/truck rate. And this isolated toll is 1,051 km from the rest of the statement. Ghost Toll also identifies a same-day return pair that needs a pass or concession check.”

Click **Download dispute packet**.

“The packet contains the transaction IDs, times and the reason to ask the issuer for verification.”

## 1:45–2:30 | Automatic future monitoring

Close the audit. Run **connected demo** or **sample trip**.

“Historical audit catches what you missed. For new activity, an authorised provider feed sends toll records automatically. Two toll debits arrive four minutes apart on the Mumbai–Pune corridor. Ghost Toll opens a case, but it refuses to choose a wrong debit without location evidence.”

Wait for the tracker update.

“The GPS record arrives late but was captured near Khalapur. Ghost Toll revises the existing case: GPS supports Khalapur and marks the Talegaon debit for review. The earlier uncertainty remains in the evidence history.”

## 2:30–3:00 | AWS close

“AWS is the workflow engine: Cognito keeps each owner’s evidence private; S3 and Textract read an opted-in statement; Lambda checks the rules; DynamoDB preserves the audit trail; EventBridge and SQS handle scheduled, late and repeated records; Location adds road context; Amplify serves the console.”

“Ghost Toll: the toll you paid for a road you may never have taken.”

Use the final deployed URL only after verifying it live. Keep the synthetic-data label visible throughout the statement-audit segment.
