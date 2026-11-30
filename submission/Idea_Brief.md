# TagMitra — Idea Brief

## The Problem

India processes **365 million FASTag transactions every month**, moving **₹7,786 crore** through toll plazas (NPCI NETC, October 2026). With 131.6 million FASTag tags issued and 3,000+ toll plazas across national and state highways, the system is massive — and largely unaudited.

**Even if just 0.1% of transactions are erroneous, that's 365,000 ghost charges every month.** At an average toll of ₹150, that's ₹5.5 crore silently taken from the wrong people — every single month.

Nobody audits their FASTag. The SMSes come in clusters. You glance, you swipe, you forget.

### The Five Types of Ghost Tolls

| Type | What Happens | How |
|------|-------------|-----|
| **Impossible Journey** | Charged at two plazas hundreds of km apart within minutes | Operator manually typed your registration number by mistake, or deliberately used a stored number |
| **Duplicate Charge** | Same plaza, same amount, same minute — charged twice for one crossing | RFID reader glitch reads tag twice, or manual charge + delayed automatic read both process |
| **Wrong Vehicle Class** | Your car (₹125) charged the truck rate (₹425) | ANPR camera or operator assigns vehicle to wrong category; common with large SUVs |
| **Phantom Toll** | Charged at a plaza on a highway you never used | Cloned tag, database error, or cross-linked wallet. The charge is geographically inconsistent with your travel pattern |
| **Missing Exemption** | Return journey within 24 hours not given the mandated concession | NHAI mandates return-trip discounts, but many plazas fail to apply them automatically |

### Who Is Affected

- **Individual car owners** who travel highways regularly — weekend trips, intercity commuters
- **Fleet operators** (logistics, trucking) with hundreds of vehicles and thousands of transactions per month. Ghost tolls are a systematic money leak
- **Truck owner-operators** — the most affected, least able to dispute. A truck crossing 20 tolls/day, 25 days/month = 500 transactions. Even 1% error = 5 wrong charges × ₹300 = ₹1,500/month lost from someone earning ₹25,000–₹40,000/month
- **Consumer rights activists and RTI filers** who want to audit the FASTag system itself

## The Solution: TagMitra

TagMitra is a web-based FASTag toll-fraud detection tool that combines **real GPS evidence** with **automated toll statement analysis** to identify erroneous charges — with mathematically undeniable proof.

### How It Works

1. **Upload your toll statement** — CSV, JSON, or image (OCR via AWS Textract)
2. **Automated 5-type audit** — The engine runs all five fraud detection algorithms against your transactions:
   - **Impossible Journey**: Calculates required speed between consecutive tolls. If it exceeds 180 km/h (using actual road distances), the charge cannot be yours. *"Required speed: 2,280 km/h. Speed of sound: 1,235 km/h. This charge is not yours."*
   - **Duplicate Charge**: Groups transactions by plaza + timestamp. Two charges at the same plaza within 60 seconds = duplicate
   - **Wrong Class**: Cross-references charge amount against published NHAI rate charts per plaza per vehicle class
   - **Phantom Toll**: Identifies isolated plazas geographically inconsistent with your travel pattern
   - **Missing Exemption**: Detects out-and-back pairs within 24 hours where NHAI return concessions should apply
3. **GPS verification** — Real-time browser GPS tracking during trips provides independent location evidence
4. **Evidence generation** — Generates downloadable complaint packets with all evidence for consumer forums or bank disputes

### What Makes It Undeniable

You cannot argue with physics. When the tool shows a judge: *"Required speed: 2,280 km/h. Speed of sound: 1,235 km/h. This charge is not yours"* — nobody in the room can disagree.

### Data Sources (All Public, No Permissions Needed)

| Data | Source | Format |
|------|--------|--------|
| Toll plaza coordinates (1,087+) | github.com/geohacker/toll-plazas-india | GeoJSON, CSV |
| Toll rates per plaza per vehicle class | NHAI Toll Information System (tis.nhai.gov.in) | Web |
| User's own transaction history | FASTag bank app / SMS / email statements | Screenshot, PDF, CSV |
| Road distances between plazas | AWS Location Service | API |
| Vehicle class from registration | Parivahan / Vaahan portal format | Registration encoding |

The user gives us THEIR data, and we check it against PUBLIC data. No government MoU required. No sensitive data access needed.

## Why TagMitra Wins

**It finds REAL MONEY that REAL PEOPLE have already lost.** Not theoretical impact. Not "could improve lives." Actual rupees, already taken, provably wrong, legally recoverable.

Out of hundreds of hackathon teams building health AI, education platforms, farming advisories, and smart city dashboards — **nobody else is building a FASTag anomaly detector.** Because it's not in any "Top 10 Hackathon Ideas" list. It's invisible — just like the problem itself.

The specificity is our moat. Nobody else is coming for this lane.

## AWS Services Used

| Service | Purpose |
|---------|---------|
| **S3** | Static frontend hosting, evidence storage with 30-day lifecycle |
| **CloudFront** | HTTPS delivery (required for browser GPS permission) |
| **DynamoDB** | User accounts, vehicle data, audit history (pay-per-request) |
| **EC2** | Application server with Python backend, reconciliation worker |
| **Textract** | OCR for toll statement images and PDFs |
| **Location Service** | Road distance calculation between toll plazas |
| **CloudWatch** | Application monitoring and logging |
| **SES** | Optional email notifications for completed audits |
| **IAM** | Least-privilege roles for all service access |

## Team

Campus to Cloud Hackathon 2026 — AWS × Techfest IIT Bombay
