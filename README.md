# FlashGuard – Phase 1: E-Commerce Bot Traffic & Server Overload Simulator

FlashGuard Phase 1 is a complete, runnable localhost baseline system that demonstrates how automated bot traffic overwhelms an e-commerce web application—causing **HTTP 503 Service Unavailable** degradation without crashing the operating-system process—and collects labeled request telemetry for future machine learning research.

> **Scope Note (Phase 1):** No ML-based bot detection is implemented yet. Ground-truth labels (`normal` vs `bot`) and scenario tags are recorded solely to build a clean dataset for Phase 2 ML model training.

---

## Architecture & Project Structure

```text
FlashGuard/
├── app.py                  # FastAPI e-commerce server, middleware & admin/telemetry routes
├── bot_sender.py           # Asyncio + aiohttp localhost traffic & bot simulator
├── monitoring.py           # Sliding-window request monitor, overload state machine & psutil metrics
├── config.py               # Configurable thresholds, safety caps & paths
├── database.py             # Thread-safe SQLite store for products, request logs & CSV export
├── requirements.txt        # Pure/ARM64-friendly Python dependencies
├── templates/
│   ├── index.html          # VoltMart e-commerce storefront
│   └── dashboard.html      # Live auto-refreshing monitoring dashboard
├── static/
│   ├── css/
│   │   └── style.css       # Shared dark-mode UI styles
│   └── js/
│       ├── store.js        # Storefront catalog, modal, Buy Now & /health status indicator
│       └── dashboard.js    # 1s live polling, HTML5 canvas charts & control actions
├── data/
│   └── experiments/        # Exported CSV datasets
└── README.md
```

---

## Default Experimental Configuration

Defined in `config.py` (configurable via environment variables or the dashboard's live configuration bar):

| Parameter | Default | Description |
| --- | --- | --- |
| `REQUEST_THRESHOLD` | `50` requests | Requests allowed inside the sliding window before overload |
| `TIME_WINDOW_SECONDS` | `10` seconds | Sliding monitoring window duration |
| `RECOVERY_PERIOD_SECONDS` | `20` seconds | Simulated HTTP 503 unavailability duration |
| `RECOVERING_GRACE_SECONDS` | `3` seconds | Post-recovery `RECOVERING` stabilization window |
| `MAX_CONCURRENT_BOT_CLIENTS` | `10` clients | Safety cap on concurrent simulated clients |
| `MAX_REQUESTS_PER_EXPERIMENT` | `200` requests | Safety cap on total requests per run |
| `MAX_EXPERIMENT_DURATION_SECONDS` | `15` seconds | Safety cap on experiment wall-clock duration |

---

## Windows PowerShell Installation (x64 & Windows ARM64 / Snapdragon X)

All dependencies (`fastapi`, `uvicorn`, `aiohttp`, `psutil`, `pydantic`) run cleanly on Windows 11 ARM64 (Snapdragon X, 16 GB RAM) with Python 3.11–3.13 and require **no CUDA GPU**.

```powershell
# 1. Navigate to the FlashGuard directory
cd C:\Users\indha\OneDrive\Documents\GitHub\FlashGuard

# 2. Create and activate a virtual environment
python -m venv .venv
.venv\Scripts\activate.bat  

# 3. Install dependencies
python -m pip install --upgrade pip
pip install -r requirements.txt
```

---

## Running the Demonstration

### 1. Start the E-Commerce Server

```powershell
.\.venv\Scripts\python.exe -m uvicorn app:app --host 127.0.0.1 --port 8000
```

Or directly:

```powershell
.\.venv\Scripts\python.exe app.py
```

### 2. Open the Storefront & Monitoring Dashboard

- **E-Commerce Storefront:** http://127.0.0.1:8000/
- **Live Monitoring Dashboard:** http://127.0.0.1:8000/dashboard
- **Health Check Endpoint:** http://127.0.0.1:8000/health

### 3. Run the Separate Bot Traffic Simulator

Open a second PowerShell terminal in the project folder and run any of the three bounded scenarios:

```powershell
# Scenario A: Normal user traffic (3 clients, realistic 0.8s–1.6s pauses)
.\.venv\Scripts\python.exe bot_sender.py --scenario A

# Scenario B: Individual bot traffic (1 automated client, rapid product polling)
.\.venv\Scripts\python.exe bot_sender.py --scenario B

# Scenario C: Coordinated flash-sale bot surge (10 clients targeting /api/flash-sale)
.\.venv\Scripts\python.exe bot_sender.py --scenario C

# Run Scenarios A, B, and C sequentially
.\.venv\Scripts\python.exe bot_sender.py --scenario all
```

Optional overrides (clamped to safe experiment limits):

```powershell
.\.venv\Scripts\python.exe bot_sender.py --scenario C --clients 10 --max-requests 150 --duration 12 --include-buy
```

### 4. Observe Overload, Recovery & Export Dataset

1. Watch the dashboard transition from `NORMAL` → `HIGH TRAFFIC` → `OVERLOAD SIMULATED` as the sliding window crosses 50 requests in 10 seconds.
2. Observe HTTP `503` responses in both `bot_sender.py` output and the live dashboard chart/table, while `/dashboard`, `/health`, and `/api/admin/reset` remain reachable.
3. Wait 20 seconds for automatic recovery (`OVERLOAD SIMULATED` → `RECOVERING` → `NORMAL`), or click **Manual Server Reset** (`POST /api/admin/reset`).
4. Click **Export Dataset (CSV)** on the dashboard (or visit `http://127.0.0.1:8000/api/experiments/export`) to download and save a timestamped CSV into `data/experiments/`.

---

## How Server Overload Simulation Works

1. **Sliding-Window Tracking (`monitoring.py`):** Each monitored request passes through FastAPI's `monitoring_middleware` (`app.py`), which records `time.monotonic()` timestamps in a thread-safe `collections.deque` and prunes timestamps older than `TIME_WINDOW_SECONDS` (10s).
2. **State Evaluation:**
   - `NORMAL`: Active window count is below 60% of `REQUEST_THRESHOLD` (`< 30` requests).
   - `HIGH TRAFFIC`: Active window count reaches `>= 60%` of threshold (`30–50` requests).
   - `OVERLOAD SIMULATED`: Triggered immediately when active window count exceeds `REQUEST_THRESHOLD` (`> 50` requests). The server sets `overload_until = now + 20s` and returns **HTTP 503** with a `Retry-After` header for protected storefront/API routes, keeping the Uvicorn process alive.
   - `RECOVERING`: Once the 20s recovery timer expires, expired window timestamps are cleared and the server enters a 3-second `RECOVERING` stabilization phase accepting normal HTTP 200 traffic before returning to `NORMAL`.
3. **Exempt Control Plane:** `/health`, `/dashboard`, `/api/monitoring/*`, `/api/admin/reset`, `/api/experiments/*`, and `/static/*` bypass overload blocking so operators can inspect telemetry, reset state, and export CSV logs even during peak overload.
4. **Data Collection (`database.py`):** Every monitored request (both `200` and `503`) is logged to SQLite (`data/flashguard.db`) with `timestamp`, `client_id`, `endpoint`, `http_method`, `response_status`, `response_time_ms`, `client_request_count`, `window_request_count`, `experiment_scenario`, and `ground_truth_label` (`normal` or `bot`)—never relying on IP address alone.

---

## Verified Sample Experiment Output

Observed end-to-end verification run against localhost:

```text
--- Scenario A Output ---
Starting Scenario A – Normal Traffic
  Total Requests : 12
  Successful 2xx : 12
  Rejected (503) : 0
  Other Errors   : 0
  Elapsed Time   : 5.64 s
  Throughput     : 2.13 req/s
  Avg Latency    : 3.35 ms

--- Scenario B Output ---
Starting Scenario B – Individual Bot Traffic
  Total Requests : 25
  Successful 2xx : 25
  Rejected (503) : 0
  Other Errors   : 0
  Elapsed Time   : 7.43 s
  Throughput     : 3.37 req/s
  Avg Latency    : 2.94 ms

--- Scenario C Output ---
Starting Scenario C – Coordinated Flash-Sale Bot Traffic
[002] flash-bot-02     GET  /api/flash-sale        -> HTTP 200   ( 10.84 ms)
...
[158] flash-bot-07     GET  /api/flash-sale        -> HTTP 503   (  2.33 ms)
[160] flash-bot-08     GET  /api/flash-sale        -> HTTP 503   (  2.71 ms)
  Total Requests : 160
  Successful 2xx : 50
  Rejected (503) : 110
  Other Errors   : 0
  Elapsed Time   : 1.19 s
  Throughput     : 134.94 req/s
  Avg Latency    : 3.03 ms

Overload & Recovery Verification:
- status=OVERLOAD SIMULATED, total=203, 503s=112, cpu=12.5%, ram=83.4%
- Automatic recovery verified: OVERLOAD SIMULATED -> RECOVERING -> NORMAL
- CSV export verified: 244 rows, labels={'normal', 'bot'}
```
