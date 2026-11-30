# TagMitra — Build Summary

## Overview

TagMitra is a full-stack web application that detects fraudulent or erroneous FASTag toll charges by combining automated transaction analysis with real GPS evidence. Built for the Campus to Cloud Hackathon (AWS × Techfest, IIT Bombay).

## Architecture

```
User's Browser
    │
    ├── HTTPS (CloudFront) ──▸ S3 (Static Frontend)
    │                              ├── index.html (49 KB, 22-page SPA)
    │                              ├── tagmitra-app.js (54 KB)
    │                              ├── tagmitra.css (30 KB)
    │                              └── config.js
    │
    └── GPS via navigator.geolocation.watchPosition()
         └── Real latitude/longitude/accuracy/timestamp
```

**Backend Architecture (EC2 deployment):**
```
CloudFront ──HTTPS──▸ Nginx ──▸ Python ThreadingHTTPServer (port 8765)
                                   ├── ec2_server.py    — HTTP handler, static files, SPA routing
                                   ├── api.py           — 17 REST API endpoints
                                   ├── local_login.py   — Auth (scrypt hashing, sessions, password reset)
                                   ├── audit.py         — 5-type fraud detection engine
                                   ├── trips.py         — Vehicle + GPS trip management
                                   ├── evidence.py      — Toll/GPS event normalization
                                   ├── service.py       — Reconciliation engine, demo data
                                   ├── storage.py       — SQLite (local) / DynamoDB (cloud)
                                   ├── ocr.py           — AWS Textract integration
                                   └── geo.py           — Haversine distance calculation
```

## Development Process

### Phase 1: Research & Data Collection
- Identified the five distinct types of FASTag anomalies from consumer court rulings and published reports
- Sourced toll plaza coordinate data (1,087+ plazas) from open-source GeoJSON datasets
- Compiled NHAI rate charts for cross-referencing vehicle class charges
- Built the national toll reference catalogue (317 KB JSON) covering rates across vehicle classes

### Phase 2: Core Fraud Detection Engine
- Implemented all five detection algorithms in Python (`audit.py`, 11.5 KB):
  - **IMPOSSIBLE_JOURNEY**: Haversine distance + time-gap speed calculation with 180 km/h threshold
  - **DUPLICATE_CHARGE**: Same-plaza grouping with 60-second window
  - **WRONG_CLASS**: Amount cross-reference against per-plaza rate catalogue
  - **PHANTOM_TOLL**: Geographic isolation scoring against travel pattern
  - **MISSING_EXEMPTION**: Out-and-back pair detection within 24-hour window
- Added evidence normalization layer (`evidence.py`) with stable source IDs and GPS voting

### Phase 3: Backend API & Authentication
- Built 17 REST endpoints covering auth, vehicles, audits, complaints, profiles, admin, and health
- Implemented scrypt password hashing with per-user 16-byte salts
- Session token management with 1-hour expiry and remember-me support
- 5-attempt rate limiting per 5 minutes to prevent brute force
- Role-based access control (admin auto-detection)
- Input validation and sanitization on all endpoints

### Phase 4: Frontend (22-Page SPA)
- Built a complete single-page application with hash-based routing
- **22 distinct pages**: Landing, Login, Register, Forgot Password, Dashboard, Vehicles, GPS Tracking, Transactions, Audit/Scanner, Complaints, Interactive Map, Reports, Profile, Settings, Activity, About, Contact, FAQ, Privacy, Terms, Admin Panel, 404
- Responsive design with CSS Grid/Flexbox — mobile, tablet, desktop breakpoints
- Dark/light mode with CSS custom properties
- Interactive charts (Chart.js) for dashboard trends and fraud distribution
- Interactive map (Leaflet.js) with toll plaza markers and flagged transaction overlay
- Drag-and-drop file upload for CSV/JSON toll statements
- Client-side CSV/JSON parsing with field auto-detection
- Full client-side audit engine (mirrors all 5 server-side checks) for offline/demo use
- Toast notifications, loading animations, keyboard shortcuts, global search
- Help chatbot with keyword matching for user guidance
- Password strength indicator on registration

### Phase 5: GPS Integration
- Real browser geolocation using `navigator.geolocation.watchPosition()`
- Trip start/stop per registered vehicle
- Accuracy filtering (only retains fixes with accuracy < 100m)
- Toll plaza proximity detection using Haversine distance
- HTTPS required for GPS permission — provided by CloudFront

### Phase 6: AWS Infrastructure
- CloudFormation template (`tagmitra-ec2-stack.json`) for one-click deployment
- Creates: EC2 (t3.micro), DynamoDB table, S3 evidence bucket, CloudFront distribution, security groups, IAM roles, CloudWatch log group
- Nginx reverse proxy with CloudFront origin verification token
- systemd service for automatic restart
- Static S3 fallback deployment for environments without EC2 access

### Phase 7: Testing & Verification
- 17/17 API endpoints verified with automated integration test suite
- All 12 Python modules verified for clean imports
- 10-transaction synthetic dataset covering all 5 fraud types
- Client-side audit verified against server-side results
- Cross-browser testing (Chrome, Edge, Firefox)
- Responsive layout verified at 320px, 768px, 1024px, 1440px

## Key Technical Decisions

| Decision | Rationale |
|----------|-----------|
| Python `http.server` instead of Flask/Express | Zero external dependencies beyond boto3; ships as a single zip |
| scrypt for password hashing | Memory-hard function resistant to GPU attacks; built into Python stdlib |
| Hash-based SPA routing | No server-side routing needed; works on S3 static hosting |
| Client-side audit fallback | Full functionality even without backend; enables offline demo |
| Haversine distance (not road distance) | Conservative lower bound — if even straight-line speed is impossible, road speed is definitely impossible |
| SQLite locally, DynamoDB in production | Same pk/sk key schema; zero-config local development |
| CSP headers with CDN allowlist | Security without breaking Chart.js, Leaflet, Font Awesome |

## File Structure

```
ghost-toll/
├── console/           # Frontend (9 files, 253 KB total)
│   ├── index.html     # 22-page SPA (49 KB)
│   ├── tagmitra-app.js # Complete application logic (54 KB)
│   ├── tagmitra.css   # Full responsive stylesheet (30 KB)
│   └── config.js      # API configuration
├── fleet/             # Backend (12 Python modules, 72 KB total)
│   ├── ec2_server.py  # HTTP server + static files (14 KB)
│   ├── api.py         # REST endpoints (8 KB)
│   ├── audit.py       # 5-type fraud engine (11.5 KB)
│   ├── local_login.py # Authentication (4 KB)
│   ├── storage.py     # SQLite/DynamoDB abstraction (4 KB)
│   └── ...            # trips, evidence, service, geo, ocr, cloud
├── data/              # Reference data (325 KB)
│   ├── toll_plazas.json
│   ├── national_toll_reference.json
│   └── netc_corridor.json
├── infra/             # Deployment
│   ├── ec2_package.py # Build script
│   └── ...
├── dist/              # Built artifacts
│   ├── tagmitra-ec2-app.zip (137 KB)
│   └── tagmitra-ec2-stack.json
└── submission/        # Hackathon deliverables
```

## Lines of Code

| Component | Lines | Language |
|-----------|-------|----------|
| Frontend JS | ~1,400 | JavaScript |
| Frontend HTML | ~1,200 | HTML |
| Frontend CSS | ~700 | CSS |
| Backend Python | ~800 | Python |
| Infrastructure | ~260 | Python |
| **Total** | **~4,360** | |

## Demo Data

The application includes a 10-transaction synthetic dataset that demonstrates all five fraud types:

| Transaction | Plaza | Type Detected |
|------------|-------|---------------|
| N-01, N-02 | Kherki Daula → Shahjahanpur | Normal (baseline) |
| N-03, G-IMP | Kherki Daula → Krishnagiri | **IMPOSSIBLE_JOURNEY** (1,700+ km in 5 min) |
| G-DUP-1, G-DUP-2 | Paranur × 2 | **DUPLICATE_CHARGE** (6 seconds apart) |
| G-CLASS | Kherki Daula | **WRONG_CLASS** (₹530 for car-class vehicle) |
| G-PHANTOM | Bhubaneswar | **PHANTOM_TOLL** (isolated, 1,400+ km from pattern) |
| G-RETURN-1, G-RETURN-2 | Kundli × 2 | **MISSING_EXEMPTION** (7h return trip) |

## Challenges & Solutions

| Challenge | Solution |
|-----------|----------|
| AWS account EC2/Lambda restrictions | Built full client-side fallback with localStorage; deployed to S3 static hosting |
| Browser GPS requires HTTPS | CloudFront provides SSL certificate; S3 HTTPS URLs also work |
| Cannot read SMS/Google Messages from browser | Designed upload-based flow; documented limitation honestly |
| Rate charts vary by plaza | Built 40-plaza reference catalogue from NHAI data; extensible to 1,087+ |
| Scrypt unavailable in browser | Server-side scrypt; client-side uses base64 encoding for static demo mode |
