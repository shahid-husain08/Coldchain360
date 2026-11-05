# ColdChain360 — Modern Cold Storage Management SaaS

ColdChain360 is a cloud-native, multi-tenant Cold Storage Management Software-as-a-Service (SaaS). It provides batch-level traceability, immutable stock movement ledgers, weighbridge gross-tare-net integrations, and visual chamber occupancy matrices.

---

## Architecture Stack

- **Frontend:** React 18, TypeScript, Vite, Tailwind CSS, React Router v6, Lucide React
- **Backend:** Python 3.11+, FastAPI, SQLAlchemy 2.0 (Async), Pydantic v2, Alembic
- **Database:** PostgreSQL 16 (ACID, row-level locking, JSONB grading attributes)
- **Containerization:** Docker & Docker Compose
- **Testing:** Pytest (Backend)

---

## Quick Start (Docker Compose)

The easiest way to run the entire stack (PostgreSQL, Backend API, and Frontend SPA):

```bash
# 1. Clone the repository and navigate into the workspace
cd ColdChain360

# 2. Start all services using Docker Compose
docker compose up --build -d

# 3. Check service health
docker compose ps
```

- **Frontend Application:** [http://localhost:5173](http://localhost:5173)
- **Backend API Docs (Swagger):** [http://localhost:8000/api/v1/docs](http://localhost:8000/api/v1/docs)
- **Health Check Endpoint:** [http://localhost:8000/health](http://localhost:8000/health)

---

## Local Development (Without Docker)

For active feature development on host machines:

### 1. Backend Setup (FastAPI)
```bash
cd backend
python -m venv .venv
# On Windows:
.venv\Scripts\activate
# On Linux/macOS:
# source .venv/bin/activate

pip install -r requirements.txt
cp .env.example .env
uvicorn app.main:app --reload --port 8000
```

### 2. Frontend Setup (Vite + React)
```bash
cd frontend
npm install
npm run dev
```

---

## Project Structure

```text
ColdChain360/
├── backend/                  # FastAPI + SQLAlchemy 2 Backend Service
│   ├── alembic/              # Database migration scripts
│   ├── app/
│   │   ├── api/v1/           # Versioned API routes & endpoints
│   │   ├── core/             # Centralized settings & security
│   │   ├── db/               # Database engine & session providers
│   │   ├── models/           # SQLAlchemy 2 Declarative ORM models
│   │   ├── schemas/          # Pydantic v2 data contracts
│   │   └── services/         # Domain business logic
│   ├── tests/                # Automated Pytest test suite
│   ├── alembic.ini           # Alembic configuration
│   ├── Dockerfile            # Production Python container image
│   └── requirements.txt      # Python dependencies
├── frontend/                 # React 18 + TypeScript + Vite Client
│   ├── public/               # Static assets
│   ├── src/
│   │   ├── components/       # Reusable layout & UI components
│   │   ├── pages/            # Application views & pages
│   │   ├── services/         # API integration client
│   │   ├── App.tsx           # Route layout
│   │   └── main.tsx          # Client entrypoint
│   ├── Dockerfile            # Multi-stage production Nginx container
│   └── package.json          # Node dependencies
├── docs/                     # Comprehensive Architectural Specs
│   ├── PRD.md                # Product Requirements Document
│   ├── MVP_SCOPE.md          # In-scope vs. Out-of-scope & Roadmap
│   ├── BUSINESS_WORKFLOWS.md # End-to-end operation flows & state machines
│   ├── ACCEPTANCE_CRITERIA.md# Gherkin verification scenarios
│   └── DEVELOPMENT_SETUP.md  # Detailed local & team onboarding guide
├── docker-compose.yml        # Multi-container local orchestration
└── README.md                 # Primary project documentation
```

---

## Documentation Links

- [docs/PRD.md](docs/PRD.md): Product requirements, personas, and domain models.
- [docs/MVP_SCOPE.md](docs/MVP_SCOPE.md): Entity relationship design and roadmap.
- [docs/BUSINESS_WORKFLOWS.md](docs/BUSINESS_WORKFLOWS.md): Detailed workflows and state machines.
- [docs/ACCEPTANCE_CRITERIA.md](docs/ACCEPTANCE_CRITERIA.md): Module-by-module testable criteria.
- [docs/DEVELOPMENT_SETUP.md](docs/DEVELOPMENT_SETUP.md): In-depth development and verification guide.

