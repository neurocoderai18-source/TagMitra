# TagMitra (Ghost Toll)

**FASTag toll-fraud detection for Indian vehicle owners — Campus to Cloud Hackathon, IIT Bombay / AWS**

TagMitra compares FASTag debits with real GPS evidence to detect fraudulent or erroneous toll charges. Users sign in, register vehicles, grant GPS permission during trips, and either upload toll statements or receive them via webhooks. When records conflict, TagMitra generates evidence packets and complaint drafts.

## Features

### Authentication & Security
- Signup, login, logout with scrypt-hashed passwords and per-user salts
- Forgot / reset password flow
- Guest login (demo mode — no account required)
- Session token management with remember-me (localStorage / sessionStorage)
- 5-attempt rate limiting per 5 minutes
- Input validation, CSP headers, HTTPS via CloudFront
- Role-based access (admin auto-detected for username "admin")

### Dashboard & Analytics
- Summary stats cards (vehicles, scans, alerts, complaints)
- Trend chart (Chart.js line chart — 7-day toll activity)
- Fraud distribution pie chart
- Recent activity feed
- Notifications panel

### Vehicle Management
- Add / edit / delete vehicles (plate number, FASTag ID, vehicle class)
- Vehicle cards with status indicators

### GPS Tracking
- Real browser `navigator.geolocation.watchPosition()` for live GPS
- Trip start/stop per vehicle
- Accuracy filtering, fix logging, toll-plaza proximity detection
- Works on HTTPS (CloudFront provides the certificate)

### Toll Audit & Fraud Detection
- 5-type audit engine:
  - **Impossible Journey** — straight-line speed exceeds physical limits
  - **Duplicate Charge** — same plaza within 60 seconds
  - **Wrong Vehicle Class** — rate mismatch against reference catalogue
  - **Phantom Toll** — isolated plaza inconsistent with travel pattern
  - **Missing Exemption** — out-and-back pair needing concession check
- CSV / JSON file upload with drag-and-drop
- Client-side fallback audit for guest mode
- Server-side full audit with all 5 checks when authenticated
- 10-transaction synthetic demo dataset

### Complaints & Evidence
- Complaint generation with downloadable text packets
- Evidence reports combining toll records + GPS fixes
- Risk scoring per finding
- Complaint history and status tracking

### Interactive Map
- Leaflet.js with OpenStreetMap tiles
- Toll plaza markers from 40-plaza catalogue
- Flagged transaction overlay
- Vehicle route visualization

### Reports
- Downloadable reports with charts
- Trend analysis and fraud summaries

### Support Pages
- About, Contact (with form), FAQ (accordion), Privacy Policy, Terms of Service
- Help chatbot with keyword matching
- Feedback form

### Admin Panel (username: "admin")
- User management (list accounts, login stats)
- System health and analytics
- Feedback and complaint review

### UI / UX
- Responsive SPA — mobile, tablet, desktop
- Dark / light mode toggle (CSS variables)
- Sidebar navigation with 22 page sections
- Loading animations, toast notifications
- Global search with fuzzy matching
- Keyboard shortcuts
- 404 error page
- Accessibility focus styles

## Architecture

```
Browser ──HTTPS──▸ CloudFront ──HTTP──▸ Nginx ──▸ Python (port 8765)
                                                   ├── ec2_server.py  (HTTP handler, static files, SPA fallback)
                                                   ├── api.py         (REST endpoints)
                                                   ├── local_login.py (auth, sessions, password reset)
                                                   ├── audit.py       (5-type fraud engine)
                                                   ├── trips.py       (vehicle + GPS management)
                                                   ├── evidence.py    (toll/GPS normalization)
                                                   ├── service.py     (reconciliation, demo data)
                                                   ├── storage.py     (SQLite local / DynamoDB cloud)
                                                   ├── ocr.py         (Textract integration)
                                                   └── geo.py         (Haversine distance)
```

**Storage:** SQLite locally, DynamoDB in production. Both use pk/sk key schema with TTL expiry.

## Quick Start (Local)

```bash
cd ghost-toll/fleet
python ec2_server.py
# Open http://127.0.0.1:8765
```

For the sample trip demo: `python fleet/preview.py` and open http://127.0.0.1:8765

## Deploy to AWS EC2

```bash
python infra/ec2_package.py
# Outputs: dist/tagmitra-ec2-app.zip + dist/tagmitra-ec2-stack.json
```

1. Upload `tagmitra-ec2-app.zip` to an S3 bucket
2. Deploy the CloudFormation stack from `tagmitra-ec2-stack.json`
3. Parameters: ArtifactBucket, OriginToken (32+ char secret), optional EmailSender
4. Stack creates: EC2 (t3.micro), DynamoDB, S3 evidence bucket, CloudFront HTTPS, CloudWatch

See [EC2 Deployment Guide](docs/EC2_DEPLOY.md) for details.

## Project Structure

| Directory | Purpose |
|-----------|---------|
| `console/` | Production frontend (index.html, tagmitra-app.js, tagmitra.css, config.js) |
| `fleet/` | Python backend (server, API, auth, audit engine, storage) |
| `data/` | Toll plaza catalogues and reference data |
| `infra/` | Packaging scripts and CloudFormation |
| `dist/` | Built deployment artifacts |
| `docs/` | Deployment guides, feed formats, source documentation |
| `submission/` | Hackathon submission materials |
| `frontend/` | Historical Lambda/S3 prototype (not used in EC2 deployment) |

## Running Tests

```bash
# Integration test
cd ghost-toll/fleet
python ../test_server.py

# Unit tests (requires boto3 + moto)
python -m unittest discover -s tests -v

# End-to-end journey (requires Playwright)
python infra/check_journey.py --ec2
```

## Limitations

- **SMS/Google Messages:** Cannot be read from a website — FASTag alerts must arrive via uploaded statements, webhooks, or S3 exports
- **Google Sign-in:** Button exists but disabled — requires OAuth client credentials
- **Email verification:** No-op without SES configuration
- **Rate catalogue:** Demo reference — must be refreshed from NHAI/issuer tariff for real disputes

## Submission

Submission materials in `submission/`. Record actual stack outputs in the checklist after live deployment.
