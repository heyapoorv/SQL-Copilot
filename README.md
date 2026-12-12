# SQL-Copilot

An AI-powered database copilot for natural-language querying, schema exploration, auto-visualization, and Human-in-the-Loop (HITL) CRUD operations across **PostgreSQL**, **MySQL**, **MongoDB**, **DuckDB**, and **SQLite** (plus uploaded CSV, Excel, and Parquet datasets).

## Key Features

- **Multi-Engine Connectors:** Async `PostgreSQL`, `MySQL`, and `SQLite` via SQLAlchemy, native `MongoDB` (`MQL`), and embedded `DuckDB` (`CSV`, `.xlsx`/`.xls`, `.parquet` ingestion).
- **Multi-Agent Pipeline (LangGraph + Gemini):** Planner, Schema Inspector, Pinecone Schema Retriever (RAG), Conversational Memory, SQL/MQL Generator, AST/Allowlist Validator, Repair Agent, Executor, Visualization Selector, and Insight Generator.
- **Human-in-the-Loop (HITL) CRUD & Rollback:** `INSERT`, `UPDATE`, and `DELETE` queries pause for user confirmation with dry-run row estimates, atomic transactions, pre-write snapshots, and one-click rollback.
- **Workspaces, Auth & Guardrails:** JWT authentication, multi-workspace RBAC, encrypted saved connection strings (`Fernet`), per-connection business rules glossary, and SSRF protection.
- **Modern Web UI (`frontend-app`):** React + Vite + Tailwind dark workspace with Landing/Auth page, streaming AI Chat Copilot, Command Palette (`Ctrl+K` / `⌘K`), System Performance Dashboard, Database Explorer, Query History, AI Workflow Monitor, and Settings.

## Project Structure

```text
.
├── backend/                 # FastAPI + LangGraph backend, Alembic migrations, pytest suite
├── frontend-app/            # React + Vite + Tailwind frontend
├── .github/workflows/ci.yml # CI pipeline (alembic, pytest, oxlint, vite build)
├── docker-compose.prod.yml  # Production multi-container stack (Postgres, Redis, Backend, Frontend)
├── .env.prod.example        # Production Docker Compose environment template
└── backend/.env.example     # Local backend environment template
```

## Local Development Setup

### 1. Backend

```powershell
cd backend
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
copy .env.example .env
# Edit backend/.env with your GEMINI_API_KEY and local settings
alembic upgrade head
python seed_db.py
uvicorn app.main:app --reload
```

### 2. Frontend

```powershell
cd frontend-app
npm install
npm run dev
```

Open `http://localhost:5173` and register your workspace account (the first user registered becomes workspace admin).

## Running Tests & Checks

### Backend

```powershell
cd backend
pytest -v
```

### Frontend

```powershell
cd frontend-app
npm run lint
npm run build
```

## Docker Production Deployment

```powershell
copy .env.prod.example .env
# Fill in strong secrets in .env (POSTGRES_PASSWORD, REDIS_PASSWORD, GEMINI_API_KEY, JWT_SECRET_KEY, CONNECTION_ENCRYPTION_KEY)
docker compose -f docker-compose.prod.yml up --build -d
```
