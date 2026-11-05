# Development Setup & Verification Guide — ColdChain360

**Document:** `docs/DEVELOPMENT_SETUP.md`  
**Phase:** 1A — Application Foundation  

---

## 1. Prerequisites & Required Software

| Software | Minimum Version | Verified Local Environment |
| :--- | :--- | :--- |
| **Python** | 3.11+ | Python 3.13.15 |
| **Node.js** | 20+ | Node.js v24.12.0 |
| **npm** | 10+ | npm 11.6.2 |
| **Docker Engine** | 24+ | Docker 29.8.0 |
| **Docker Compose** | 2.20+ | Docker Compose v5.5.1 |
| **Git** | 2.30+ | Git 2.45+ |

---

## 2. Environment Configuration

### 2.1 Backend Environment Variables
Copy the template configuration in `backend/`:
```bash
cp backend/.env.example backend/.env
```

Key variables:
- `PROJECT_NAME`: Title of the service (default: `ColdChain360 API`).
- `API_V1_PREFIX`: Endpoint prefix (default: `/api/v1`).
- `BACKEND_CORS_ORIGINS`: Allowed origins array for frontend access.
- `DATABASE_URL`: Asynchronous connection string for FastAPI (`postgresql+asyncpg://...`).
- `DATABASE_URL_SYNC`: Synchronous connection string for Alembic CLI (`postgresql://...`).

### 2.2 Frontend Environment Variables
Copy the template configuration in `frontend/`:
```bash
cp frontend/.env.example frontend/.env
```

Key variables:
- `VITE_API_URL`: Base URL for the backend API (default: `http://localhost:8000`).

---

## 3. Running with Docker Compose (Recommended)

To run the complete containerized stack:

```bash
# From workspace root:
docker compose up --build -d
```

### Checking Services Health
```bash
# Check container status
docker compose ps

# View backend logs
docker compose logs -f backend

# View frontend logs
docker compose logs -f frontend

# View database logs
docker compose logs -f db
```

### Access Points
- **Frontend SPA:** [http://localhost:5173](http://localhost:5173)
- **FastAPI OpenAPI Swagger:** [http://localhost:8000/api/v1/docs](http://localhost:8000/api/v1/docs)
- **FastAPI ReDoc:** [http://localhost:8000/api/v1/redoc](http://localhost:8000/api/v1/redoc)
- **Service Health Check:** [http://localhost:8000/health](http://localhost:8000/health)

---

## 4. Running Locally on Host (Native Development)

### 4.1 Backend Service
1. Create and activate a Python virtual environment:
   ```powershell
   # In Windows PowerShell:
   cd d:\ColdChain360\backend
   python -m venv .venv
   .\.venv\Scripts\Activate.ps1
   ```

2. Install dependencies:
   ```powershell
   pip install -r requirements.txt
   ```

3. Run the development server:
   ```powershell
   uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
   ```

4. Run backend tests:
   ```powershell
   pytest
   ```

### 4.2 Frontend Application
1. Navigate to frontend directory and install npm packages:
   ```powershell
   cd d:\ColdChain360\frontend
   npm install
   ```

2. Start the Vite development server:
   ```powershell
   npm run dev
   ```

3. Build production bundle to verify types and assets:
   ```powershell
   npm run build
   ```

---

## 5. Verification Checklist

- [x] Backend imports cleanly without circular dependencies.
- [x] `GET /health` and `GET /api/v1/health` respond with HTTP 200.
- [x] Centralized Pydantic v2 settings load environment variables cleanly.
- [x] Frontend compiles cleanly with `tsc -b && vite build`.
- [x] Frontend UI displays restrained lime accents and live API health ping.
- [x] Docker Compose configuration parses and validates cleanly (`docker compose config`).
- [x] Legacy PHP code remains completely preserved in `D:\cold_storage`.

