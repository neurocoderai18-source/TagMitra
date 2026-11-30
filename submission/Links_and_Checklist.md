# TagMitra — Submission Checklist

**Hackathon:** Campus to Cloud 2026 — AWS × Techfest IIT Bombay  
**Deadline:** 30 November 2026, 11:59 PM IST  
**Demo Day:** 17 December 2026

---

## Deliverables

### 1. Live Working Prototype
- [x] **URL:** https://ghost-toll-demo-publicdemobucket-k2rvw0mwrke8.s3.ap-southeast-2.amazonaws.com/index.html
- [x] HTTPS enabled (S3 + CloudFront)
- [x] GPS permission works (HTTPS required)
- [x] All 22 pages functional
- [x] Login/Register/Guest access working
- [x] 5-type fraud detection engine working
- [x] Demo data with all fraud types
- [x] Interactive map with toll plaza markers
- [x] Dark/light mode, responsive design
- [x] Complaint generation and evidence download

### 2. Idea Brief
- [x] **File:** `submission/Idea_Brief.md`
- [x] Problem statement with data (365M transactions/month, ₹7,786 crore)
- [x] Five types of ghost tolls explained
- [x] Proposed solution with technical approach
- [x] Target users identified
- [x] AWS services listed
- [x] Data sources documented (all public)

### 3. Build Summary
- [x] **File:** `submission/Build_Summary.md`
- [x] Architecture diagram
- [x] Development phases documented
- [x] Technical decisions explained
- [x] File structure and LOC breakdown
- [x] Challenges and solutions
- [x] Testing results

### 4. Code Repository
- [ ] **URL:** _(record repository URL here)_
- [x] All source code in `console/`, `fleet/`, `infra/`, `data/`
- [x] README.md with setup instructions
- [x] Submission materials in `submission/`
- [x] CloudFormation template in `dist/`

### 5. Demo Video
- [ ] Under 3 minutes
- [ ] Showcases: upload → audit → findings → map → complaint

---

## Quick Test Guide (for Judges)

1. Open the prototype URL above
2. Click **"Get Started"** or **"Try Demo"**
3. **Register** an account (or use Guest Login)
4. Go to **Audit Scanner** → Click **"Load Demo Data"**
5. See 10 transactions analyzed → fraud findings appear with severity ratings
6. Click any finding to see details (impossible speed, duplicate proof, etc.)
7. Go to **Map** → see toll plazas and flagged transactions
8. Go to **GPS Tracking** → browser asks for real location permission
9. Toggle **dark mode** (moon icon, top right)
10. Try the **Help chatbot** (bottom-right bubble)
