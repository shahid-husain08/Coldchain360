# ColdChain360 — PostgreSQL Docker Database & pgAdmin 4 Connection Report

**Project:** ColdChain360  
**Host Environment:** Windows 10/11 x64  
**Database Engine:** PostgreSQL 16.15 (Alpine Linux)  
**Docker Container:** `coldchain360_db`  
**Persistent Docker Volume:** `coldchain360_postgres_data`  
**Internal Port:** `5432/tcp`  
**Published Host Port:** `127.0.0.1:5433`  
**Target Database:** `coldchain360_db`  
**Database User:** `postgres`  
**Date:** March 2026  

---

## 1. Executive Summary & Root Cause Analysis

### 1.1 The Conflict
When attempting to connect pgAdmin 4 to PostgreSQL on default port `5432`, pgAdmin connected to a native Windows PostgreSQL service rather than the Docker container hosting the ColdChain360 database:
- **Native Host Service:** Windows service `postgresql-x64-18` (PostgreSQL 18, PID `8120`) was already running and listening globally on `0.0.0.0:5432` and `[::]:5432`.
- **Existing pgAdmin View:** pgAdmin 4 connected to this native Windows PostgreSQL service, which displayed only its own empty/default `postgres` database.
- **Docker Container Status:** `coldchain360_db` was running healthy on internal port `5432`, but had no published port on the Windows host due to the port 5432 conflict.

### 1.2 Data Integrity Guarantee
- The persistent volume `coldchain360_postgres_data` was **strictly preserved**.
- No destructive commands (`docker compose down -v`, `docker volume rm`) were executed.
- All 25 database tables, indexes, sequences, and live data (e.g., 578 users, 250 warehouses, 301 customers, 34 bookings) remain completely intact.
- Unrelated Docker containers (e.g., `tenderflow_*`) were left untouched.

---

## 2. Port Architecture & Solution Strategy

### 2.1 Architectural Decision: Host Port 5433 -> Container Port 5432
To avoid modifying or stopping the host's native PostgreSQL 18 service, we mapped the container's PostgreSQL port to host port `5433`:
- **Docker Container Internal Port:** `5432` (retained, ensuring intra-compose container communications like `db:5432` remain standard and unaffected).
- **Windows Host Binding:** `127.0.0.1:5433` (bound strictly to localhost loopback for security, preventing exposure across external interfaces).
- **Docker Compose Port Directive:** `"127.0.0.1:${POSTGRES_PORT:-5433}:5432"`

### 2.2 Configuration Updates

| Configuration File | Setting | Previous Value | Updated Value |
| :--- | :--- | :--- | :--- |
| `docker-compose.yml` | `db.ports` | `127.0.0.1:${POSTGRES_PORT:-5432}:5432` | `127.0.0.1:${POSTGRES_PORT:-5433}:5432` |
| `docker-compose.yml` | `backend.environment.DATABASE_URL` | `...@db:5432/...` | `...@db:5432/...` (Intact) |
| `D:\ColdChain360\.env` | `POSTGRES_PORT` | `5432` | `5433` |
| `D:\ColdChain360\.env` | `DATABASE_URL` | `...@localhost:5432/...` | `...@127.0.0.1:5433/coldchain360_db` |
| `D:\ColdChain360\.env` | `DATABASE_URL_SYNC` | `...@localhost:5432/...` | `postgresql+psycopg2://...@127.0.0.1:5433/coldchain360_db` |
| `backend\.env` | `POSTGRES_PORT` | `5432` | `5433` |
| `backend\.env` | `POSTGRES_SERVER` | `localhost` | `127.0.0.1` |
| `backend\.env` | `DATABASE_URL` | `...@localhost:5432/...` | `...@127.0.0.1:5433/coldchain360_db` |
| `backend\.env` | `DATABASE_URL_SYNC` | `...@localhost:5432/...` | `postgresql+psycopg2://...@127.0.0.1:5433/coldchain360_db` |
| `backend\app\core\config.py` | `POSTGRES_PORT` (Default) | `5432` | `5433` |
| `backend\app\core\config.py` | `DATABASE_URL` (Default) | `...@localhost:5432/...` | `...@127.0.0.1:5433/coldchain360_db` |

---

## 3. Verification & Health Audit

### 3.1 Container Re-creation & Health Check
Re-creation was performed safely via `docker compose up -d --no-deps db`.
```text
CONTAINER ID   IMAGE                STATUS                   PORTS                      NAMES
b83893bfc2cd   postgres:16-alpine   Up 3 minutes (healthy)   127.0.0.1:5433->5432/tcp   coldchain360_db
```

### 3.2 Persistent Volume Verification
```text
Volume Name: coldchain360_postgres_data
Mount Point: /var/lib/postgresql/data
Source: /var/lib/docker/volumes/coldchain360_postgres_data/_data
State: Attached, Read-Write (rw)
```

### 3.3 Database Content & Row Counts
Verified directly against `coldchain360_db`:
- **PostgreSQL Version:** 16.15 on x86_64-pc-linux-musl (Alpine Linux)
- **Public Tables Count:** 25 tables
- **Key Table Records:**
  - `users`: 578 records
  - `warehouses`: 250 records
  - `customers`: 301 records
  - `bookings`: 34 records

All schema tables verified:
`alembic_version`, `batch_locations`, `booking_allocations`, `bookings`, `chambers`, `customers`, `document_sequences`, `floors`, `gate_passes`, `goods_receipt_lines`, `goods_receipts`, `inventory_batch_status_logs`, `inventory_batches`, `organizations`, `outward_dispatch_items`, `outward_dispatch_returns`, `outward_dispatches`, `outward_order_lines`, `outward_orders`, `physical_stock_counts`, `refresh_sessions`, `stock_movements`, `storage_slots`, `users`, `warehouses`.

### 3.4 Host Backend Engine Verification
1. **Async Engine (`asyncpg`):**
   ```text
   Configured DATABASE_URL: 127.0.0.1:5433/coldchain360_db
   Connected successfully via async engine!
   Database: coldchain360_db | User: postgres | Public tables: 25
   ```
2. **Synchronous Engine (`psycopg2`):**
   ```text
   Connected successfully via sync engine!
   Database: coldchain360_db | User: postgres | Warehouses count: 250
   ```
3. **Alembic Migration CLI:**
   ```text
   INFO  [alembic.runtime.migration] Context impl PostgresqlImpl.
   INFO  [alembic.runtime.migration] Will assume transactional DDL.
   009_reporting_indexes
   ```

---

## 4. Step-by-Step pgAdmin 4 Registration Guide

Follow these steps to register and view the ColdChain360 database in pgAdmin 4:

### Step 1: Open pgAdmin 4
Launch **pgAdmin 4** on your Windows desktop.

### Step 2: Register a New Server
1. In the left **Browser** tree, right-click on **Servers** (or **Server Groups**).
2. Select **Register** &rarr; **Server...**.

### Step 3: Configure the "General" Tab
- **Name:** `ColdChain360 (Docker)` (or any preferred identifier)
- **Server group:** `Servers`

### Step 4: Configure the "Connection" Tab
Fill in the following fields:
- **Host name/address:** `127.0.0.1` (or `localhost`)
- **Port:** `5433` *(Important: Must be 5433, not 5432)*
- **Maintenance database:** `coldchain360_db` *(Important: Set directly to coldchain360_db)*
- **Username:** `postgres`
- **Password:** `<POSTGRES_PASSWORD>` *(Enter the password defined in your `.env` file)*
- **Save password?:** Toggle **Yes** (checked) so you do not need to re-type it on every launch.

> **Note:** Leave all other tabs (SSL, SSH Tunnel, Advanced) at their default settings.

### Step 5: Save & Connect
1. Click **Save**.
2. pgAdmin 4 will immediately establish connection to the containerized PostgreSQL 16 engine on port `5433`.

### Step 6: Browse Tables and Data
1. In the left Browser tree, expand:
   `Servers` &rarr; `ColdChain360 (Docker)` &rarr; `Databases` &rarr; `coldchain360_db` &rarr; `Schemas` &rarr; `public` &rarr; `Tables`.
2. You will see all 25 tables (including `users`, `warehouses`, `customers`, `bookings`, `inventory_batches`, etc.).
3. Right-click on any table (e.g. `warehouses`) &rarr; **View/Edit Data** &rarr; **First 100 Rows** to view live records.

### Step 7: Run Verification Query
Open the **Query Tool** (Tools &rarr; Query Tool or click the Query Tool icon) and execute:
```sql
SELECT 
    current_database() AS database_name,
    current_user AS connected_user,
    inet_server_port() AS server_port,
    version() AS postgres_version;
```
Expected output:
- `database_name`: `coldchain360_db`
- `connected_user`: `postgres`
- `server_port`: `5432` (container's internal port)
- `postgres_version`: `PostgreSQL 16.15 on x86_64-pc-linux-musl...`

---

## 5. Troubleshooting & Operational Tips

1. **"Connection refused" error in pgAdmin:**
   - Verify the Docker container is running:
     ```powershell
     docker ps --filter name=coldchain360_db
     ```
   - If not running, start it from `D:\ColdChain360`:
     ```powershell
     docker compose up -d db
     ```

2. **Connecting to Native Windows Postgres by Mistake:**
   - If pgAdmin shows only the default `postgres` database and no `coldchain360_db`, check the registered port. Port `5432` points to the native Windows PostgreSQL service; port `5433` points to ColdChain360 Docker PostgreSQL.

3. **Docker Compose Restart Instructions:**
   - Never use `docker compose down -v` as the `-v` flag removes named volumes.
   - Safe restart command:
     ```powershell
     docker compose restart db
     ```
   - Or to recreate without touching volumes:
     ```powershell
     docker compose up -d --no-deps db
     ```

