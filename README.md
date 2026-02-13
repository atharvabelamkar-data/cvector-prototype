# CVector Prototype

A working prototype of an industrial energy optimization platform for green hydrogen production. It ingests real-time sensor data via MQTT, fuses it with electricity market prices and weather forecasts, and runs a linear programming (LP) optimizer to find a lower-cost production schedule — demonstrating the concept of price-responsive production scheduling.

**Core concept:** The LP optimizer attempts to shift hydrogen production toward cheaper electricity hours while respecting physical constraints (ramp rates, capacity limits, minimum output). Results use synthetic data and simplified asset models, so the dollar figures are illustrative rather than precise — but the architecture and optimization approach are representative of how this works in production.

---

## Architecture

```
                        ┌──────────────────┐
                        │  Sensor Simulator │  (Python)
                        │  5 assets, 5s pub │
                        └────────┬─────────┘
                                 │ MQTT
                                 ▼
┌─────────────────┐    ┌──────────────────┐    ┌──────────────────────────┐
│  Market Data    │    │   MQTT Broker    │    │     Ingestion Service    │
│  Fetcher        │    │  (Mosquitto)     │───▶│  (TypeScript/Node.js)    │
│  (Python)       │    └──────────────────┘    │  Zod validation, batch   │
│                 │                            │  inserts, idempotency    │
│  - EIA API      │                            └────────────┬─────────────┘
│  - Open-Meteo   │                                         │
└────────┬────────┘                                         │
         │                                                  ▼
         │              ┌───────────────────────────────────────────────┐
         └─────────────▶│            TimescaleDB (PostgreSQL)          │
                        │                                               │
                        │  sensor_readings    (hypertable, 5s intervals)│
                        │  electricity_prices (hypertable, hourly)      │
                        │  weather_data       (hypertable, hourly)      │
                        │  optimization_results (LP solver output)      │
                        │  scenarios          (what-if analyses)        │
                        └───────────────────┬───────────────────────────┘
                                            │
                        ┌───────────────────┤
                        ▼                   ▼
              ┌──────────────────┐  ┌──────────────────┐
              │ Modeling Engine  │  │  GraphQL API      │
              │ (Python)        │  │  (Apollo Server 4) │
              │                 │  │                    │
              │ - Feature       │  │  - Dashboard query │
              │   Assembly      │  │  - Optimization    │
              │ - LP Optimizer  │  │  - Scenarios       │
              │ - Scenario      │  │  - AI Explanations │
              │   Engine        │  │    (OpenAI)        │
              │                 │  │                    │
              │ Runs every 60s  │  └────────┬───────────┘
              └──────────────────┘           │
                                            ▼
                                  ┌──────────────────┐
                                  │  React Dashboard  │
                                  │  (Vite + Recharts)│
                                  │                   │
                                  │  - Market prices  │
                                  │  - Plant ops      │
                                  │  - Savings hero   │
                                  │  - Schedule chart │
                                  │  - Scenario cards │
                                  │    + AI explain   │
                                  └──────────────────┘
```

---

## Tech Stack

| Layer | Technology | Purpose |
|-------|-----------|---------|
| **Messaging** | Eclipse Mosquitto (MQTT) | Sensor data pub/sub at 5-second intervals |
| **Database** | TimescaleDB (PostgreSQL) | Time-series hypertables with automatic partitioning |
| **Ingestion** | TypeScript / Node.js | Zod schema validation, batch inserts, idempotency |
| **Market Data** | Python | EIA electricity prices + Open-Meteo weather API |
| **Optimizer** | Python / PuLP (CBC solver) | Linear programming for production scheduling |
| **API** | Apollo Server 4 (GraphQL) | Type-safe API with JSON scalar for JSONB fields |
| **AI Layer** | OpenAI GPT-4o-mini | Natural language scenario explanations |
| **Dashboard** | React + Recharts + Apollo Client | Real-time dark-themed dashboard with 10s polling |
| **Orchestration** | Docker Compose | 8 containers on a bridge network |

---

## Quick Start

### Prerequisites

- Docker and Docker Compose
- An OpenAI API key (optional, for AI scenario explanations)

### 1. Clone and configure

```bash
git clone <repo-url>
cd cvector-prototype
cp .env.example .env
```

Edit `.env` and add your OpenAI API key (optional):

```env
OPENAI_API_KEY=sk-proj-...
```

### 2. Start everything

```bash
docker-compose up --build -d
```

This starts 8 services. Wait ~2 minutes for initialization.

### 3. Verify it's running

```bash
# Check all containers are up
docker-compose ps

# Watch the modeling engine (should show savings every 60s)
docker-compose logs -f modeling
```

You should see output like:

```
⚡ Step 4: Running LP optimizer...
   ✅ Optimization solved: $XXXXX total cost
   💰 Baseline cost (flat schedule): $XXXXX
   ⭐ SAVINGS: $XXXX (XX%)
```

Note: Exact numbers vary based on the current synthetic price pattern. The savings represent the optimizer's best effort given ramp rate and capacity constraints — not a precise production forecast.

### 4. Access the interfaces

| Interface | URL | Description |
|-----------|-----|-------------|
| **Dashboard** | http://localhost:3000 | React dashboard with live data |
| **GraphQL Playground** | http://localhost:4000/graphql | Interactive API explorer |
| **MQTT Broker** | localhost:1883 | MQTT (for debugging with MQTT Explorer) |
| **TimescaleDB** | localhost:5432 | PostgreSQL (user: `cvector`, password: `cvector_dev`) |

---

## Services

### 1. Sensor Simulator (`services/sensor-simulator/`)

Simulates a hydrogen production plant with 5 industrial assets publishing telemetry every 5 seconds via MQTT.

**Assets:**
| Asset | Type | Capacity (MW) | Efficiency | Metrics |
|-------|------|:-------------:|:----------:|---------|
| Electrolyzer Bank A | electrolyzer | 5 – 25 | 72% | temperature, pressure, power_consumption, output_rate |
| Electrolyzer Bank B | electrolyzer | 5 – 25 | 70% | temperature, pressure, power_consumption, output_rate |
| Compressor Unit 1 | compressor | 2 – 10 | 85% | temperature, pressure, power_consumption |
| Cooling Tower | cooling_tower | 3 – 15 | 90% | temperature, power_consumption |
| Water Treatment | water_treatment | 1 – 8 | 95% | temperature, pressure, output_rate |

**Realism features:**
- Sinusoidal temperature patterns (daily cycle)
- Time-of-day correlated power consumption (higher during business hours)
- Physics-based output rates (output = power x efficiency)
- 2% anomaly injection (spikes, dropouts, drift)

**MQTT topic pattern:** `cvector/{facility_id}/sensors/{asset_id}/{metric_name}`

### 2. Ingestion Service (`services/ingestion/`)

TypeScript/Node.js service that subscribes to MQTT and writes to TimescaleDB.

- **Zod validation** on every incoming message (schema enforcement)
- **1-second batch inserts** for performance (not one-by-one)
- **Idempotency** via `ON CONFLICT DO NOTHING` (safe against MQTT redelivery)
- **Stats logging** every 30 seconds (messages received, validated, rejected, inserted)

### 3. Market Data Fetcher (`services/market-data/`)

Python service that pulls external market context every 5 minutes.

- **Electricity prices:** EIA API with synthetic fallback. Realistic ERCOT patterns with peak/off-peak variation and 5% price spike probability.
- **Weather forecasts:** Open-Meteo API (real data). 48-hour forecast for Houston, TX. Includes temperature, wind speed, solar irradiance.

### 4. Modeling Engine (`services/modeling/`)

Python service that runs the optimization pipeline every 60 seconds.

**Pipeline steps:**
1. **Feature Assembly** — Merges sensor data + market prices + weather using TimescaleDB's `time_bucket('1 hour', time)` for hourly aggregation
2. **LP Optimizer** — Solves the production scheduling problem (see section below)
3. **Scenario Engine** — Runs 4 what-if analyses with modified inputs
4. **DB Writer** — Saves results to `optimization_results` and `scenarios` tables

### 5. GraphQL API (`services/api/`)

Apollo Server 4 with PostgreSQL backend.

**Key queries:**
- `dashboardSummary` — Current plant status + optimization savings (the demo number)
- `latestOptimization` — Full optimization result with hourly schedule
- `scenarios` — All what-if scenario results
- `electricityPrices` — Historical ERCOT prices

**Mutation:**
- `explainScenario` — Sends scenario data to OpenAI, returns natural language explanation

### 6. React Dashboard (`services/dashboard/`)

Vite + React + TypeScript + Recharts + Apollo Client.

**4 sections:**
1. **Market Data** — Current ERCOT electricity price with color-coded bar chart (green < $30, yellow $30-50, red > $50)
2. **Plant Operations** — Live hydrogen output (kg/h), power consumption (MW), and production cost ($/kg)
3. **Optimization Engine** — Savings hero number, baseline vs optimized comparison, 24h production schedule chart, shift-by-shift operating plan
4. **What-If Scenarios** — 4 clickable scenario cards with cost impact deltas and AI-generated explanations

**Auto-refresh:** Apollo Client polls every 10-30 seconds depending on the query.

---

## How the LP Optimizer Works

The optimizer solves this problem: *"Given forecasted electricity prices and plant constraints, what hourly production schedule minimizes energy cost while meeting output targets?"*

### Formulation

**Decision variables:**
```
production[asset, hour]  =  MW output for each asset at each hour  (continuous)
```

**Objective — Minimize total energy cost:**
```
Minimize  Σ  (production[a,h] / efficiency[a]) × electricity_price[h]
        a,h
```

The division by efficiency converts production MW to power consumed MW. Multiplying by price gives the dollar cost.

**Constraints:**

1. **Capacity bounds** — Each asset has physical min/max limits:
   ```
   min_capacity[a] ≤ production[a,h] ≤ max_capacity[a]     ∀ asset a, hour h
   ```

2. **Ramp rate** — Equipment can't change output too fast (5 MW/hour max):
   ```
   |production[a,h] - production[a,h-1]| ≤ 5 MW             ∀ a, h > 0
   ```

3. **Minimum daily output** — Contractual obligation (12,000 kg H2/day):
   ```
   Σ production[a,h] × efficiency[a] × 1000 / 55 ≥ 12,000 kg
   a,h
   ```
   (55 kWh/kg is the typical electrolysis energy requirement)

### Baseline Comparison

The **baseline** is running all assets at (max + min) / 2 capacity for all 24 hours — a "flat schedule" that ignores price signals. This is what a plant without optimization would do.

**Savings = Baseline cost - Optimized cost**

The optimizer saves money by attempting to ramp UP during cheaper electricity hours and DOWN during expensive ones, subject to the physical constraints above.

### Caveats

This is a prototype demonstration, not a production-grade optimizer:

- **Synthetic price data** — The electricity prices are generated with realistic patterns but don't come from a real market. The price variation may not be dramatic enough to drive large production swings.
- **Ramp rate constraints limit responsiveness** — With a 5 MW/hour ramp limit across 5 assets, the optimizer can't instantly shift all production to the cheapest hours. The schedule reflects gradual transitions, not perfect price tracking.
- **Simplified asset models** — Real electrolyzers have nonlinear efficiency curves, startup/shutdown costs, and maintenance windows that aren't modeled here.
- **Baseline comparison is generous** — The "flat schedule" baseline (running at average capacity all day) is a worst-case comparison. A real plant operator would already do some manual price avoidance.

The dollar savings figures are illustrative of the optimization concept, not precise predictions.

### Result

- 120 decision variables (5 assets x 24 hours)
- ~471 constraints
- Solved in < 1 second by CBC solver (open-source, bundled with PuLP)

---

## Database Schema

The database has 7 tables organized into 3 layers:

### Relational Metadata
- **`facilities`** — Plant info (name, location, capacity)
- **`assets`** — Equipment within a plant (electrolyzer, compressor, etc.)

### Time-Series Data (Hypertables)
- **`sensor_readings`** — High-frequency telemetry (5-second intervals). Auto-partitioned by TimescaleDB.
- **`electricity_prices`** — Hourly ERCOT electricity prices ($/MWh)
- **`weather_data`** — Hourly weather forecasts (temperature, wind, solar)

### Model Outputs
- **`optimization_results`** — LP solver output with schedule and savings
- **`scenarios`** — What-if analysis results
- **`forecasts`** — Time-series predictions (table exists, not used in prototype)

---

## Inspecting the Database

Connect to the database from your host machine:

```bash
docker exec -it cvector-prototype-timescaledb-1 psql -U cvector -d cvector
```

Or from any SQL client: `postgresql://cvector:cvector_dev@localhost:5432/cvector`

### Check data volumes

```sql
-- How many sensor readings?
SELECT COUNT(*) FROM sensor_readings;

-- How many electricity prices?
SELECT COUNT(*) FROM electricity_prices;

-- How many optimization results?
SELECT COUNT(*) FROM optimization_results;

-- How many scenarios?
SELECT COUNT(*) FROM scenarios;
```

### View facility and assets

```sql
-- Facility info
SELECT id, name, location, capacity_mw FROM facilities;

-- All assets with capacity and efficiency
SELECT name, asset_type, min_capacity, max_capacity, efficiency, status
FROM assets
ORDER BY name;
```

### Inspect sensor data

```sql
-- Latest sensor readings per metric
SELECT metric_name, unit,
       ROUND(AVG(value)::numeric, 2) as avg_value,
       COUNT(*) as readings
FROM sensor_readings
WHERE time > NOW() - INTERVAL '5 minutes'
GROUP BY metric_name, unit
ORDER BY metric_name;

-- Hourly aggregation using TimescaleDB time_bucket
SELECT
    time_bucket('1 hour', time) AS hour,
    metric_name,
    ROUND(AVG(value)::numeric, 2) as avg_value,
    COUNT(*) as count
FROM sensor_readings
WHERE facility_id = 'a1b2c3d4-e5f6-7890-abcd-ef1234567890'
    AND time > NOW() - INTERVAL '6 hours'
GROUP BY hour, metric_name
ORDER BY hour DESC, metric_name;
```

### Inspect electricity prices

```sql
-- Recent prices with peak/off-peak classification
SELECT
    time,
    ROUND(price_per_mwh::numeric, 2) as price,
    CASE
        WHEN price_per_mwh < 30 THEN 'OFF-PEAK'
        WHEN price_per_mwh > 50 THEN 'PEAK'
        ELSE 'MODERATE'
    END as classification
FROM electricity_prices
WHERE region = 'ERCOT'
ORDER BY time DESC
LIMIT 24;

-- Price statistics
SELECT
    ROUND(MIN(price_per_mwh)::numeric, 2) as min_price,
    ROUND(AVG(price_per_mwh)::numeric, 2) as avg_price,
    ROUND(MAX(price_per_mwh)::numeric, 2) as max_price,
    COUNT(*) as data_points
FROM electricity_prices
WHERE region = 'ERCOT'
    AND time > NOW() - INTERVAL '24 hours';
```

### Inspect optimization results (the key output)

```sql
-- Latest optimization summary
SELECT
    created_at,
    ROUND(objective_value::numeric, 2) as optimized_cost,
    ROUND(savings_vs_baseline::numeric, 2) as savings,
    ROUND((savings_vs_baseline / (objective_value + savings_vs_baseline) * 100)::numeric, 1) as savings_pct
FROM optimization_results
ORDER BY created_at DESC
LIMIT 5;

-- Hourly production schedule from latest optimization
SELECT
    (elem->>'hour')::int as hour,
    ROUND(SUM((elem->>'production_mw')::numeric), 1) as total_mw,
    ROUND(AVG((elem->>'electricity_price_mwh')::numeric), 1) as price
FROM optimization_results,
     jsonb_array_elements(schedule) AS elem
WHERE created_at = (SELECT MAX(created_at) FROM optimization_results)
GROUP BY (elem->>'hour')::int
ORDER BY hour;

-- Per-asset production at each hour
SELECT
    (elem->>'hour')::int as hour,
    elem->>'asset_name' as asset,
    ROUND((elem->>'production_mw')::numeric, 1) as production_mw,
    ROUND((elem->>'cost_usd')::numeric, 2) as cost_usd
FROM optimization_results,
     jsonb_array_elements(schedule) AS elem
WHERE created_at = (SELECT MAX(created_at) FROM optimization_results)
ORDER BY (elem->>'hour')::int, elem->>'asset_name';

-- Constraints that were applied
SELECT
    constraints_applied
FROM optimization_results
ORDER BY created_at DESC
LIMIT 1;
```

### Inspect scenario results

```sql
-- All scenarios with cost impact
SELECT
    scenario_name,
    ROUND((result_summary->>'total_cost')::numeric, 2) as scenario_cost,
    ROUND((compared_to_baseline->>'cost_delta')::numeric, 2) as cost_delta,
    ROUND((compared_to_baseline->>'cost_delta_pct')::numeric, 1) as delta_pct,
    compared_to_baseline->>'recommendation' as recommendation
FROM scenarios
WHERE created_at = (
    SELECT MAX(created_at) FROM scenarios
    WHERE scenario_name = 'Price Spike +30%'
)
ORDER BY scenario_name;

-- Scenario history (how results change over time)
SELECT
    scenario_name,
    created_at,
    ROUND((compared_to_baseline->>'cost_delta')::numeric, 0) as cost_delta
FROM scenarios
ORDER BY created_at DESC
LIMIT 20;
```

### Useful diagnostic queries

```sql
-- Data freshness check (how recent is each data type?)
SELECT 'sensor_readings' as source,
       MAX(time) as latest,
       EXTRACT(EPOCH FROM NOW() - MAX(time)) as seconds_ago
FROM sensor_readings
UNION ALL
SELECT 'electricity_prices',
       MAX(time),
       EXTRACT(EPOCH FROM NOW() - MAX(time))
FROM electricity_prices
UNION ALL
SELECT 'optimization_results',
       MAX(created_at),
       EXTRACT(EPOCH FROM NOW() - MAX(created_at))
FROM optimization_results;

-- Table sizes (TimescaleDB)
SELECT
    hypertable_name,
    pg_size_pretty(hypertable_size(format('%I.%I', hypertable_schema, hypertable_name)::regclass)) as size,
    num_chunks
FROM timescaledb_information.hypertables;
```

---

## GraphQL API Reference

### Dashboard Summary

The primary query for the dashboard. Returns the key metrics and the savings number.

```graphql
{
  dashboardSummary(facilityId: "a1b2c3d4-e5f6-7890-abcd-ef1234567890") {
    facilityName
    currentOutputKgH
    currentPowerConsumptionKw
    currentElectricityPriceMwh
    optimizedSavings24h
    scenarioCount
    lastModelRun
  }
}
```

### Latest Optimization

Returns the full optimization result including the hourly production schedule.

```graphql
{
  latestOptimization(facilityId: "a1b2c3d4-e5f6-7890-abcd-ef1234567890") {
    objectiveValue
    savingsVsBaseline
    schedule
    constraintsApplied
    createdAt
  }
}
```

### Scenarios

Returns all what-if scenario results with cost deltas.

```graphql
{
  scenarios(facilityId: "a1b2c3d4-e5f6-7890-abcd-ef1234567890") {
    scenarioName
    parameters
    resultSummary
    comparedToBaseline
  }
}
```

### Electricity Prices

```graphql
{
  electricityPrices(region: "ERCOT", hoursBack: 24) {
    time
    pricePerMwh
  }
}
```

### AI Scenario Explanation (Mutation)

Generates a natural language explanation of a scenario using OpenAI.

```graphql
mutation {
  explainScenario(
    facilityId: "a1b2c3d4-e5f6-7890-abcd-ef1234567890"
    scenarioName: "Price Spike +30%"
  ) {
    scenarioName
    explanation
    data {
      resultSummary
      comparedToBaseline
    }
  }
}
```

---

## Debugging

### Service logs

```bash
# All services
docker-compose logs -f

# Specific service
docker-compose logs -f modeling
docker-compose logs -f ingestion
docker-compose logs -f api

# Last N lines
docker-compose logs --tail=50 modeling
```

### Common issues

**Modeling service shows "No feature data available":**
The sensor simulator and ingestion service need a few minutes to populate enough data. Wait 2-3 minutes after startup.

**Dashboard shows "Waiting for optimizer...":**
The modeling pipeline runs every 60 seconds. Wait for one full cycle. Check `docker-compose logs modeling` for errors.

**Scenario AI explanation fails:**
Verify your `OPENAI_API_KEY` is set in `.env`. The scenarios still work without it — you just won't get the natural language explanations.

**Database connection errors:**
TimescaleDB has a healthcheck. Dependent services wait for it. If issues persist:

```bash
# Check database is healthy
docker exec cvector-prototype-timescaledb-1 pg_isready -U cvector

# Restart everything cleanly
docker-compose down
docker-compose up --build -d
```

### Rebuild a specific service

```bash
docker-compose build <service-name>
docker-compose up -d --force-recreate <service-name>
```

### Reset everything (fresh start)

```bash
docker-compose down -v    # -v removes the database volume
docker-compose up --build -d
```

---

## What-If Scenarios

The scenario engine re-runs the optimizer with modified inputs:

| Scenario | What Changes | Expected Direction |
|----------|-------------|-------------------|
| **Price Spike +30%** | All electricity prices increase 30% | Cost increases; optimizer tries to shift more to remaining cheap hours |
| **Price Drop -20%** | All electricity prices decrease 20% | Cost decreases proportionally |
| **Electrolyzer Offline** | Largest electrolyzer removed from optimization | Reduced capacity; may become infeasible if output target can't be met |
| **Demand Surge +20%** | Minimum daily output increases 20% | Cost increases; optimizer has less flexibility to avoid expensive hours |

Each scenario shows: feasibility, cost delta vs baseline, and an actionable recommendation. Exact dollar impacts vary with the current synthetic price pattern.

---

## Project Structure

```
cvector-prototype/
├── docker-compose.yml              # 8 services orchestration
├── .env                            # Environment variables (API keys)
├── .env.example                    # Template for .env
├── CLAUDE.md                       # Build plan and instructions
├── README.md                       # This file
│
├── infrastructure/
│   ├── db/
│   │   └── init.sql                # TimescaleDB schema + seed data
│   └── mqtt/
│       └── mosquitto.conf          # MQTT broker config
│
└── services/
    ├── sensor-simulator/           # Python MQTT publisher
    │   ├── Dockerfile
    │   ├── requirements.txt
    │   └── simulator.py
    │
    ├── ingestion/                  # TypeScript MQTT → DB pipeline
    │   ├── Dockerfile
    │   ├── package.json
    │   ├── tsconfig.json
    │   └── src/
    │       ├── index.ts
    │       ├── mqtt-subscriber.ts
    │       ├── schema-validator.ts
    │       └── db-writer.ts
    │
    ├── market-data/                # Python market context fetcher
    │   ├── Dockerfile
    │   ├── requirements.txt
    │   └── src/
    │       ├── fetcher.py
    │       ├── eia_client.py
    │       ├── weather_client.py
    │       └── db_writer.py
    │
    ├── modeling/                   # Python optimization engine
    │   ├── Dockerfile
    │   ├── requirements.txt
    │   └── src/
    │       ├── runner.py
    │       ├── feature_assembly.py
    │       ├── optimizer.py        # LP solver (PuLP)
    │       ├── scenario_engine.py
    │       └── db_writer.py
    │
    ├── api/                        # GraphQL API server
    │   ├── Dockerfile
    │   ├── package.json
    │   ├── tsconfig.json
    │   └── src/
    │       ├── index.ts
    │       ├── db.ts
    │       ├── schema.ts
    │       ├── lib/
    │       │   └── openai.ts
    │       └── resolvers/
    │           ├── dashboard.ts
    │           ├── optimization.ts
    │           ├── scenarios.ts
    │           └── mutations.ts
    │
    └── dashboard/                  # React frontend
        ├── Dockerfile
        ├── nginx.conf
        ├── package.json
        ├── vite.config.ts
        ├── tsconfig.json
        ├── index.html
        └── src/
            ├── main.tsx
            ├── App.tsx
            ├── App.css
            └── lib/
                └── apollo-client.ts
```

---

## Key Design Decisions

**TimescaleDB over plain PostgreSQL** — The `time_bucket()` function enables efficient hourly aggregation of high-frequency sensor data. Hypertables auto-partition by time, making queries over millions of rows fast. This is a core CVector capability.

**MQTT for sensor data** — Industry standard for IoT. The topic hierarchy (`cvector/{facility}/{asset}/{metric}`) enables selective subscription and natural data routing.

**PuLP (CBC solver) for optimization** — Open-source, no license fees, fast enough for 120-variable problems (< 1 second). The optimization is a proof-of-concept — production systems would use CPLEX or Gurobi with more detailed asset models and real market data.

**GraphQL over REST** — Type-safe API that lets the frontend request exactly the data it needs. The `JSON` scalar type handles JSONB fields (schedules, parameters) without over-specifying nested types.

**Synthetic market data with realistic patterns** — Real-time ERCOT spot prices aren't available via public API. The synthetic generator produces peak/off-peak patterns with occasional price spikes. The price variation is enough to show the optimizer responding to signals, though the resulting schedule won't perfectly track price inversely due to ramp rate and capacity constraints.

**60-second optimization cycle** — Fast enough for demos. In production, this would be configurable (5-minute to hourly depending on market volatility).

---

## What's Simplified vs. Production

| This Prototype | Production System |
|----------------|-------------------|
| Synthetic sensor data | Real PLC/SCADA integration via OPC-UA or Modbus |
| Synthetic electricity prices | Direct ERCOT/NYISO/PJM API integration |
| 5 assets, single facility | Hundreds of assets across multiple facilities |
| PuLP CBC solver | CPLEX or Gurobi for larger-scale problems |
| Single-node Docker Compose | Kubernetes with horizontal scaling |
| 60-second optimization | Configurable cadence with event-triggered re-optimization |
| OpenAI for explanations | Fine-tuned model or rule-based explanations |
| No authentication | OAuth2 / SSO with role-based access |
| In-memory MQTT | MQTT with persistence and QoS 2 guarantees |
