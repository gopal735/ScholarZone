# ScholarZone

**Global Scholarship Discovery Platform** — An independently developed proprietary software project by Gopal (GitHub: [gopal735](https://github.com/gopal735)).

> **Copyright © 2026 Gopal (GitHub: gopal735). All Rights Reserved.**  
> This is proprietary software. No open-source license is granted. See [COPYRIGHT.md](COPYRIGHT.md) for full terms.

---

## 🎯 Project Purpose

ScholarZone is a global scholarship discovery platform that helps students find official-source-informed scholarship opportunities worldwide. The public catalogue is served by the live backend API (`/api/scholarships`, `/api/scholarships/stats`, `/api/scholarships/{id}`) backed by the authoritative database. There is no static-snapshot runtime mode and no silent snapshot fallback: when the API cannot answer, the frontend surfaces an unavailable state (`ScholarshipApiError`). A version-controlled JSON snapshot (`frontend/public/scholarships-snapshot.json`; snapshot artifact metadata: generated 2026-11-27, 771 public records) is used for Vercel-edge SEO routing/real-404 handling and sitemap/CI validation — not the browser catalogue data source.

### Key Differentiators

| Aspect | Approach |
|--------|----------|
| **Architecture** | Live API-backed catalogue: public browsing reads authoritative backend API; no silent static snapshot fallback; unavailable state on API failure |
| **Data Integrity** | Reproducible CI pipeline regenerates snapshot from canonical sources |
| **Verification** | Records link to official source URLs; `last_verified_at` tracked where available |
| **Cost Model** | Provider/cost limits are deployment-specific; see ZERO_PAID_LIMITS.md (reference) |
| **Match Engine** | Deterministic, arithmetic-only fit scoring — no ML, no LLMs |

---

## ✨ Implemented Features

### Public Catalogue (Live API-backed)
- **Scholarship Directory** — Filter by country, degree, funding, deadline month, status; full-text search; sortable; paginated (12/page); list/detail load from the live API
- **Scholarship Detail Pages** — Rich editorial layout with hero image, quick facts, funding breakdown, eligibility, requirements, documents, English requirements, application method, official sources, verification record (loaded from live API)
- **Country Explorer** — Browse scholarships by country (65 countries)
- **Compare** — Side-by-side comparison of up to 4 scholarships (localStorage)
- **Saved Scholarships** — Personal bookmarking (localStorage)
- **Sitemap & SEO** — `sitemap.xml` is generated from the snapshot by `frontend/scripts/build-sitemap.mjs` during prebuild/CI; Vercel edge `frontend/middleware.js` uses the snapshot for SEO head/canonical and real 404 for unknown detail IDs (not catalogue data to the app), JSON-LD structured data, canonical URLs, meta tags

### Match Engine (API-Backed, Deterministic)
- **POST `/api/scholarships/match`** — Scores a student profile against all scholarships
- **Eligibility Gate** — Three verdicts: `ELIGIBLE` / `NEEDS_VERIFICATION` / `INELIGIBLE` (hard gate, runs before scoring)
- **Fit Scoring** — 7 weighted dimensions (Academic 25%, Field 20%, Funding 20%, Requirements 15%, Language 10%, Preference 5%, Timing 5%)
- **Coverage & Sensitivity** — Reports measurable coverage % and mathematical sensitivity range
- **Confidence Score** — Record trust (data completeness 35%, provenance 25%, requirement explicitness 25%, freshness 15%)
- **Readiness Score** — Application actionability (eligibility certainty 30%, requirement completeness 20%, language 15%, application 15%, deadline 20%)
- **Profile Strength** — Student input completeness (academic 25%, study goal 25%, language 20%, funding 20%, identity 10%)
- **Deterministic** — Same inputs → byte-identical output; no clock, randomness, or network in scoring path
- **Free-Text Parser** — Optional deterministic NLP for profile input (curated table lookup, no LLM)

### Student Dashboard (Authenticated)
- **Applications Workspace** — Track applications through stages (Draft → Submitted → Under Review → Decision)
- **Saved Scholarships** — Persisted via API
- **Match History** — Re-run previous profiles

### Supervisor Discovery (Research Feature)
- **Professor/Researcher Directory** — Academic contacts with official source provenance and evidence tracking
- **Official Source Verification** — PDF extraction, page discovery, evidence tracking
- **Verification Pipeline** — Multi-stage review with confidence scoring

### Admin & Maintenance
- **Image Review** — Approve/reject scholarship images with provenance
- **Automated Maintenance** — GitHub Actions cron for verification, snapshot regeneration
- **Expired-Cycle Purge** — 7-gate preflight workflow (manual dispatch; production validation pending)
- **Build Provenance** — Embedded git SHA in deployed artefacts for deployment verification

---

## 🏗 Technology Stack

### Frontend
| Technology | Version | Purpose |
|------------|---------|---------|
| React | 19.2.8 | UI framework |
| React Router | 7.18.2 | Client-side routing |
| Vite | 8.2.0 | Build tool & dev server |
| Vitest | 5.0.3 | Unit/integration testing |
| ESLint | 10.8.0 | Linting |
| Motion | 13.5.1 | Animations |
| Three.js | 0.160.0 | 3D hero background |

### Backend
| Technology | Version | Purpose |
|------------|---------|---------|
| FastAPI | 0.141.1 | API framework |
| SQLAlchemy | 2.0.x | ORM |
| PostgreSQL (Neon) | — | Primary database |
| Pydantic | 2.13.4 | Validation & serialization |
| Uvicorn | 0.52.1 | ASGI server |
| pytest | — | Testing |

### Infrastructure & CI/CD
| Service | Purpose | Status |
|---------|---------|--------|
| **Vercel** | Frontend hosting (static, automatic deployments) | Configured (deployment/health owner-side verification) |
| **GitHub Actions** | CI/CD, scheduled maintenance, snapshot generation | Active |
| **SnapDeploy** | Backend API hosting (container) | Configured (deployment/health owner-side verification) |
| **Neon PostgreSQL** | Database (0.5 GB free, 190 compute hrs/mo reference tier) | Active |
| **Resend** | Email verification (3,000/mo free reference tier) | Active |
| **Cloudflare Pages** | Evaluated alternative for frontend | Configured (deployment/health owner-side verification) |

### Data Pipeline
- **Canonical Source**: `backend/app/data/verified_scholarships.py` (ingestion records with official_source_url)
- **Runtime Catalogue**: public browsing reads the live backend API backed by the authoritative database
- **Snapshot Artifact (SEO/sitemap/CI)**: `backend/scripts/build_public_snapshot.py` → `frontend/public/scholarships-snapshot.json`; used for Vercel edge SEO routing/real-404 handling and sitemap/CI validation (not browser catalogue data source)
- **CI Workflow**: `.github/workflows/catalogue-snapshot.yml` (triggers on backend changes, validates, commits snapshot artifact)
- **Zero-Paid Guard**: `.github/workflows/zero-paid-guard.yml` (scans for paid-dep/secret patterns, validates snapshot artifact)

---

## 📊 Architecture Overview

```
┌─────────────────────────────────────────────────────────────────┐
│                          VERCEL                                 │
│  ┌─────────────────────────────────────────────────────────┐   │
│  │  frontend/dist (static build)                           │   │
│  │  ├── index.html                                         │   │
│  │  ├── assets/ (JS, CSS, immutable cache)                 │   │
│  │  ├── scholarships-snapshot.json  ← SEO/sitemap artifact │   │
│  │  └── sitemap.xml                                        │   │
│  └─────────────────────────────────────────────────────────┘   │
│         │ (browser SPA)                 │ (edge request)        │
│         ▼                               ▼                       │
│  ┌────────────────────────────┐  ┌───────────────────────────┐  │
│  │ scholarshipService.js      │  │ middleware.js             │  │
│  │ (live API only)            │  │ uses snapshot for SEO     │  │
│  │ on failure: unavailable    │  │ head/canonical + real 404 │  │
│  │ (ScholarshipApiError)      │  │ (not catalogue data)      │  │
│  └─────────────┬──────────────┘  └─────────────┬─────────────┘  │
└────────────────┼───────────────────────────────┼────────────────┘
                 │                               │ reads artifact
                 ▼                               │
┌─────────────────────────────────┐              │
│   BACKEND API (FastAPI)         │   ┌──────────┴──────────────┐
│   /api/scholarships*            │   │  scholarships-snapshot  │
│   /api/scholarships/match       │   │  (version-controlled    │
│   /dashboard/* /admin/*         │   │   artifact)             │
└────────────────┬────────────────┘   └──────────▲──────────────┘
                 │                               │
                 ▼                               │
┌─────────────────────────────────┐   ┌──────────┴──────────────┐
│   NEON POSTGRESQL (authoritative│   │ build_public_snapshot.py│
│   scholarships, users, apps...) │   │ + build-sitemap.mjs/CI  │
└─────────────────────────────────┘   └─────────────────────────┘
```

> **Deployment/health verification:** owner-side. Confirm current frontend/backend deployment, revision, and API health via release/deployment evidence before claiming production status.

### Data Flow

1. **Ingestion** → `verified_scholarships.py` (manual curation with official_source_url)
2. **Seed** → `scripts/seed_real_scholarships.py` → Neon PostgreSQL (authoritative)
3. **Snapshot artifact** → `scripts/build_public_snapshot.py` → `scholarships-snapshot.json` (CI; used for SEO middleware/sitemap/CI validation)
4. **Deploy** → Deploy frontend and backend per release process (confirm targets/health via owner-side verification)
5. **Browse** → Frontend reads live backend API (`/api/scholarships*`); on failure shows unavailable state (no silent snapshot fallback)
6. **Match** → API queries Neon, runs pure engine, returns scored results

---

## 🔒 Runtime / Cost Notes

- Public catalogue browsing requires a reachable frontend, a reachable backend API, and the authoritative database (not a no-API static mode).
- On API failure the frontend surfaces an unavailable state (`ScholarshipApiError`); there is no silent snapshot fallback.
- The version-controlled JSON snapshot is a generated artifact used for Vercel edge SEO routing/real-404 handling and sitemap/CI validation — not a silent runtime catalogue fallback.
- `staticScholarshipService.js` exists as a snapshot utility but has no runtime imports outside tests.
- Provider/cost limits are deployment-specific; see [ZERO_PAID_ARCHITECTURE_REPORT.md](ZERO_PAID_ARCHITECTURE_REPORT.md) and [ZERO_PAID_LIMITS.md](ZERO_PAID_LIMITS.md) as reference material.

---

## 📚 API Documentation

### Public Endpoints (No Auth)

| Endpoint | Method | Description |
|----------|--------|-------------|
| `/api/scholarships` | GET | Paginated list (query: search, country, degree, funding, deadline_month, status, sort, page, limit) |
| `/api/scholarships/stats` | GET | Headline figures (total, countries, fully_funded, verified) |
| `/api/scholarships/{id}` | GET | Single scholarship detail |
| `/api/scholarships/match` | POST | Match engine — score profile against catalogue |
| `/api/scholarships/match/profile-options` | GET | Curated form options (countries, degrees, fields, etc.) |
| `/api/scholarships/match/parse-profile` | POST | Deterministic free-text profile parser |
| `/api/countries` | GET | List countries with scholarship counts |
| `/api/countries/{code}` | GET | Scholarships for a country |

### Authenticated Endpoints (Session Cookie)

| Endpoint | Method | Description |
|----------|--------|-------------|
| `/api/auth/register` | POST | Register |
| `/api/auth/login` | POST | Login |
| `/api/auth/me` | GET | Current user |
| `/api/dashboard/*` | * | Student dashboard |
| `/api/applications/*` | * | Application workspace |
| `/api/mentor/*` | * | Mentor chat |
| `/api/admin/*` | * | Admin review |

### Internal Endpoints (Cron/Workers)

No public/internal HTTP maintenance-dispatch endpoint is exposed. The former `/internal/maintenance/dispatch` Vercel cron target was removed (returns 404 by design). Maintenance runs via the direct worker (`python -m app.jobs.scholarzone_maintenance ...`) in controlled GitHub Actions/operator contexts; do not add an unauthenticated HTTP trigger.

---

## 🚀 Setup & Development

### Prerequisites
- Node.js 20+
- Python 3.11+
- PostgreSQL (local or Neon)

### Frontend
```bash
cd frontend
npm install
npm run dev          # Dev server at localhost:5173
npm run build        # Production build to dist/
npm run test         # Vitest
npm run lint         # ESLint
```

### Backend
```bash
cd backend
python -m venv .venv
source .venv/bin/activate  # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env       # Configure DATABASE_URL, etc.
python -m app.main         # Runs at localhost:8000
pytest                     # Run tests
```

### Environment Variables

**Frontend** (`.env` or Vite config):
```env
VITE_API_BASE_URL=/api                    # Dev proxy
VITE_API_BASE_URL=https://api.example.com # Production
VITE_CANONICAL_ORIGIN=https://scholarzone.example.com
```

**Backend** (`.env`):
```env
DATABASE_URL=postgresql://user:pass@host/db
ENVIRONMENT=development|production|test
ALLOWED_ORIGINS=https://scholarzone.example.com,http://localhost:5173
RESEND_API_KEY=re_...
SECRET_KEY=...
```

---

## 🧪 Tests & CI

### Test Suites

| Suite | Location | Tests (Local) | Coverage |
|-------|----------|---------------|----------|
| Frontend Unit | `frontend/src/**/*.test.{js,jsx}` | 264 | Components, hooks, services, utils |
| Frontend Contracts | `frontend/src/*.test.js` | 30 | Sitemap, SEO, middleware |
| Backend Matching Engine | `backend/tests/test_matching_engine.py` | 117 | Fit arithmetic, eligibility, determinism |
| Backend Visibility + Matching API | `backend/tests/test_public_*.py, test_matching_api.py` | 118 | HTTP contract, CORS, visibility |

### CI Workflows (`.github/workflows/`)

| Workflow | Trigger | Purpose |
|----------|---------|---------|
| `ci.yml` | Push/PR | Lint, test, build (frontend + backend) |
| `catalogue-snapshot.yml` | Push to master (backend/) | Regenerate & validate snapshot artifact + sitemap |
| `zero-paid-guard.yml` | Push/PR | Scan frontend for paid-dep/secret patterns; validate snapshot artifact |
| `production-purge-preflight.yml` | Manual dispatch | Safe expired-cycle purge (7 gates; preflight, production validation pending) |
| `frontend.yml` | Push/PR (frontend/) | Frontend-specific checks |
| `deploy.yml` | Push to master | Deployment workflow (confirm targets/health via owner-side verification) |

> **Note**: Test counts above reflect local verification. Remote GitHub Actions status should be checked via the Actions tab for the latest run results.

### Run Locally
```bash
# Frontend
cd frontend && npm run test && npm run lint && npm run build

# Backend
cd backend && pytest -v
```

---

## 📸 Screenshots

> *Screenshots to be added. Confirm deployment/health via owner-side release evidence before citing live status.*

| View | Description |
|------|-------------|
| Home Page | Hero with 3D graduation cap, featured scholarships, live stats |
| Scholarships Directory | Filterable, sortable, paginated grid (12/page) |
| Scholarship Detail | Editorial layout: hero, quick facts, funding, eligibility, verification |
| Match Engine | Profile form → ranked results with fit bands, confidence, readiness |
| Student Dashboard | Applications workspace, saved scholarships, match history |
| Supervisor Discovery | Searchable academic directory with verification status |

---

## 🗺 Roadmap

### Near Term (v1.1)
- [ ] Dark mode toggle (theme context exists, UI pending)
- [ ] Offline-first Service Worker for static catalogue
- [ ] Advanced search: multi-select filters, save search
- [ ] Email alerts for new scholarships matching profile

### Medium Term (v1.2)
- [ ] University programme pages (reverse lookup: scholarships for programme X)
- [ ] Deadline calendar view (monthly grid)
- [ ] Export comparison to PDF/CSV
- [ ] Multi-language UI (i18n framework)

### Long Term (v2.0)
- [ ] AI-assisted profile completion (local, deterministic — no external LLM calls)
- [ ] Collaborative application workspace (shared drafts, mentor review)
- [ ] Mobile app (React Native, same static snapshot)
- [ ] Institutional partnership dashboard

---

## 📄 Documentation

| Document | Description |
|----------|-------------|
| [COPYRIGHT.md](COPYRIGHT.md) | Ownership & proprietary notice |
| [ZERO_PAID_ARCHITECTURE_REPORT.md](ZERO_PAID_ARCHITECTURE_REPORT.md) | Architecture overview / deployment reference |
| [ZERO_PAID_LIMITS.md](ZERO_PAID_LIMITS.md) | Provider limits / cost reference |
| [CLOUDFLARE_PAGES_EVALUATION.md](CLOUDFLARE_PAGES_EVALUATION.md) | Cloudflare Pages config & analysis |
| [backend/docs/scholarzone-match-engine.md](backend/docs/scholarzone-match-engine.md) | Match engine specification (696 lines) |
| [backend/docs/SCHOLARSHIP_INGESTION.md](backend/docs/SCHOLARSHIP_INGESTION.md) | Data ingestion process |
| [docs/operations/purge/](docs/operations/purge/) | Production purge preflight gates (7 gates) |
| [FINAL_COMPLETION_REPORT.md](FINAL_COMPLETION_REPORT.md) | Final gate status & verification |

---

## 👤 Author

**Gopal** — Independent Software Developer  
GitHub: [@gopal735](https://github.com/gopal735)  
Repository: [gopal735/ScholarZone](https://github.com/gopal735/ScholarZone)

---

## ⚖️ License & Ownership

**This is proprietary software. No open-source license is granted.**

- **Copyright © 2026 Gopal (GitHub: gopal735). All Rights Reserved.**
- See [COPYRIGHT.md](COPYRIGHT.md) for full terms.
- Third-party dependencies retain their original licenses (see `frontend/package.json`, `backend/requirements.txt`).
- Scholarship data aggregated from public official sources; no copyright claimed over factual data.

> Published on GitHub for portfolio demonstration and code review under GitHub Terms of Service. Publication does not constitute a license grant.