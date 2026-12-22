# Twiggy Genie

Full-stack AI-assisted food discovery and ordering platform built on the Twiggy Genie v1 dataset.

## Repository Structure

```text
.
├── backend/              # FastAPI + SQLAlchemy + PostgreSQL backend
│   ├── app/
│   │   ├── core/         # Environment-based configuration
│   │   ├── db/           # SQLAlchemy engine, session, and base model
│   │   └── main.py       # FastAPI application and /api/health endpoint
│   └── requirements.txt  # Minimal Python dependencies
├── frontend/             # React + Vite + Tailwind CSS + ESLint frontend
│   ├── src/
│   │   ├── lib/          # Environment-based API client
│   │   └── App.jsx       # Application shell with backend health check
│   └── package.json
├── twiggy_genie_v1/      # Supplied dataset (120 restaurants, 3,000 dishes, 40 intents)
├── evals/                # Evaluation harness for the 40 sample user intents
├── docs/                 # Project documentation & dataset analysis
│   └── DATASET_ANALYSIS.md
├── ARCHITECTURE.md       # System architecture and design decisions
├── .env.example          # Environment variable template
└── .gitignore
```

## Dataset Location & Redistribution

- The unmodified dataset resides in [twiggy_genie_v1/](file:///D:/Twiggy%20Genie/twiggy_genie_v1/) (`restaurants.json`, `restaurants.csv`, `dishes.json`, `dishes.csv`, `intents.json`, `README.md`).
- The original archive (`*.zip`) is excluded from Git via `.gitignore`, and all dataset files are preserved without modification.
- Dataset origin: India AI Open, Round 2, AI Engineer (Build). No separate license file was supplied; treat the dataset as competition/evaluation data and do not redistribute outside the project scope without permission.
- See [docs/DATASET_ANALYSIS.md](file:///D:/Twiggy%20Genie/docs/DATASET_ANALYSIS.md) for the verified schema, constraints, prompt-injection examples, and edge cases.

## Quick Start

### 1. Environment Configuration

Copy `.env.example` to `.env` and adjust values as needed:

```bash
cp .env.example .env
```

### 2. Backend (FastAPI)

```bash
cd backend
python -m venv .venv
# Windows PowerShell:
.\.venv\Scripts\Activate.ps1
# macOS/Linux:
# source .venv/bin/activate

pip install -r requirements.txt
uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

Verify health endpoint: `GET http://127.0.0.1:8000/api/health`

### 3. Frontend (React + Vite + Tailwind CSS)

```bash
cd frontend
npm install
npm run dev
```

Open `http://localhost:5173` in your browser.
