# CVector Prototype — Build Plan (Updated Thursday Morning)

> **Status:** Phase 1 COMPLETE. Data backbone running. Phase 2 starts now.
> **Deadline:** Friday 1pm recruiter call. Must be demo-ready by Friday morning.
> **This file is the single source of truth.** Follow it exactly.

---

## WHAT'S ALREADY BUILT (DO NOT REBUILD)

Phase 1 is done and working. All of the following services are running via `docker-compose up`:

### ✅ Infrastructure
- `docker-compose.yml` — 8 services defined, health checks, cvector-network
- `infrastructure/mqtt/mosquitto.conf` — MQTT broker on port 1883 + WebSocket on 9001
- `infrastructure/db/init.sql` — Full schema with TimescaleDB hypertables, seed data for facility + 5 assets

### ✅ Sensor Simulator (Python)
- `services/sensor-simulator/simulator.py`
- Publishes every 5 seconds to `cvector/{facility_id}/sensors/{asset_id}/{metric_name}`
- 5 assets with realistic patterns: sinusoidal temperature, time-based power consumption, physics-based output rate
- 2% anomaly injection (spikes, dropouts, drift)
- Asset UUIDs are hardcoded to match init.sql seed data:
  - `11111111-1111-1111-1111-111111111111` — Electrolyzer Bank A
  - `22222222-2222-2222-2222-222222222222` — Electrolyzer Bank B
  - `33333333-3333-3333-3333-333333333333` — Compressor Unit 1
  - `44444444-4444-4444-4444-444444444444` — Cooling Tower
  - `55555555-5555-5555-5555-555555555555` — Water Treatment
- Facility ID: `a1b2c3d4-e5f6-7890-abcd-ef1234567890`

### ✅ Ingestion Service (TypeScript/Node.js)
- `services/ingestion/src/` — index.ts, mqtt-subscriber.ts, schema-validator.ts, db-writer.ts
- Subscribes to `cvector/#`, validates with Zod, batch inserts every 1 second
- Idempotency via `ON CONFLICT DO NOTHING`
- Stats logging every 30 seconds

### ✅ Market Data Fetcher (Python)
- `services/market-data/src/` — fetcher.py, eia_client.py, weather_client.py, db_writer.py
- Electricity: EIA API with synthetic fallback (realistic peak/off-peak patterns, 5% spike probability)
- Weather: Open-Meteo API (real data, 48-hour forecast for Houston)
- Runs every 5 minutes

### ✅ Data Volumes Confirmed
- `sensor_readings`: ~3,400 rows after 2 minutes of running
- `electricity_prices`: 288 rows (72 hours of data)
- `weather_data`: 48 rows (48-hour forecast)

---

## BUGS ALREADY FIXED (DO NOT REINTRODUCE)

### Bug 1: Zod datetime validation too strict
- **Problem:** `z.string().datetime()` rejected Python's microsecond-precision ISO timestamps
- **Fix:** Changed to `z.string().min(1, 'timestamp cannot be empty')` — let PostgreSQL handle parsing
- **Location:** `services/ingestion/src/schema-validator.ts`

### Bug 2: Timezone-naive datetime comparison in weather client
- **Problem:** `datetime.fromisoformat(timestamps[i])` returned naive datetime, couldn't subtract from `datetime.now(timezone.utc)`
- **Fix:** Added `.replace(tzinfo=timezone.utc)` to parsed forecast times
- **Location:** `services/market-data/src/weather_client.py`

### General Pattern: All timestamps must be timezone-aware (UTC). Use `TIMESTAMPTZ` in PostgreSQL, `.replace(tzinfo=timezone.utc)` in Python, ISO8601 with Z suffix in JSON.

---

## PHASE 2 — INTELLIGENCE + API (Thursday — TODAY)

### Build order: Feature Assembly → Optimizer → Scenario Engine → Forecaster → Runner → GraphQL API
### Priority: LP Optimizer is the showpiece. Get it working first, then the API. Forecaster is nice-to-have.

---

### 2A. Feature Assembly

**File:** `services/modeling/src/feature_assembly.py`

Merges operational + market data into model-ready features. This is the "fusion" — CVector's core value.

```python
def assemble_features(db_conn, facility_id: str, hours_back: int = 24) -> pd.DataFrame:
    """
    Query sensor_readings and market data, align to hourly buckets, return merged DataFrame.
    
    Output columns:
    - time (hourly bucket)
    - avg_power_consumption_kw (from sensor_readings where metric_name='power_consumption')
    - avg_temperature_c (from sensor_readings where metric_name='temperature')
    - avg_pressure_bar (from sensor_readings where metric_name='pressure')
    - total_output_kg_h (from sensor_readings where metric_name='output_rate')
    - electricity_price_mwh (from electricity_prices, region='ERCOT')
    - ambient_temp_c (from weather_data)
    - wind_speed_ms (from weather_data)
    - solar_irradiance_wm2 (from weather_data)
    
    Derived columns:
    - energy_cost_per_kg = (avg_power_consumption_kw * electricity_price_mwh / 1000) / total_output_kg_h
    - capacity_utilization_pct = total_output_kg_h / max_capacity * 100
    
    Handle missing data: forward-fill market data, interpolate sensor gaps.
    """
```

**SQL for sensor aggregation:**
```sql
SELECT 
    time_bucket('1 hour', time) AS bucket,
    metric_name,
    AVG(value) as avg_value
FROM sensor_readings
WHERE facility_id = %s
    AND time > NOW() - INTERVAL '%s hours'
    AND quality = 'good'
GROUP BY bucket, metric_name
ORDER BY bucket;
```

**SQL for electricity prices:**
```sql
SELECT time, price_per_mwh
FROM electricity_prices
WHERE region = 'ERCOT'
    AND time > NOW() - INTERVAL '%s hours'
ORDER BY time;
```

**Important:** Use `time_bucket()` — it's a TimescaleDB function. This is a talking point in the interview.

---

### 2B. LP Optimizer (THIS IS THE SHOWPIECE)

**File:** `services/modeling/src/optimizer.py`

**What it solves:** "Given forecasted electricity prices and plant constraints, what is the optimal hourly production schedule for the next 24 hours to minimize energy cost while meeting output targets?"

```python
import pulp

def optimize_production(
    electricity_prices: list[float],  # 24 hourly prices ($/MWh)
    assets: list[dict],               # from DB: {id, name, max_capacity, min_capacity, efficiency}
    min_daily_output_kg: float = 5000.0,  # contractual minimum
    max_ramp_rate: float = 5.0,       # MW/hour change limit per asset
) -> dict:
    """
    Returns:
    {
        'objective_value': float,          # total optimized energy cost ($)
        'baseline_cost': float,            # cost if running flat at avg capacity ($)
        'savings_vs_baseline': float,      # $ saved
        'schedule': [
            {'hour': 0, 'asset_id': '...', 'production_mw': 15.0, 'power_cost': 450.0},
            ...
        ],
        'constraints_applied': {
            'min_daily_output_kg': 5000,
            'max_ramp_rate': 5.0,
            'assets_online': 5
        }
    }
    """
```

**LP Formulation:**
```
Decision variables:
    production[asset][hour] = MW of production for each asset at each hour (continuous)

Minimize:
    Σ over all hours h, all assets a:
        (production[a][h] / efficiency[a]) × electricity_price[h] / 1000

Subject to:
    # Capacity bounds
    min_capacity[a] <= production[a][h] <= max_capacity[a]   ∀ a, h
    
    # Daily output minimum (convert MW to kg using efficiency and physics)
    Σ over all h, a: production[a][h] × efficiency[a] / 55.0 × 1000 >= min_daily_output_kg
    # (55 kWh/kg is realistic hydrogen electrolysis energy requirement)
    
    # Ramp rate constraint
    -max_ramp_rate <= production[a][h] - production[a][h-1] <= max_ramp_rate   ∀ a, h>0
```

**Baseline comparison:**
```python
# Baseline = flat production at average capacity, ignoring price signals
baseline_production = (max_capacity + min_capacity) / 2  # per asset per hour
baseline_cost = sum(
    (baseline_production / efficiency) * price / 1000
    for price in electricity_prices
    for asset in assets
)
savings = baseline_cost - optimized_cost
```

**The savings number is the entire demo.** If you get "$2,400 saved over 24 hours by shifting production to off-peak," that proves CVector's value proposition.

**Dependencies:** `PuLP`

---

### 2C. Scenario Engine

**File:** `services/modeling/src/scenario_engine.py`

Runs the optimizer with modified inputs to answer "what-if" questions.

```python
SCENARIOS = [
    {
        'name': 'Price Spike +30%',
        'description': 'Electricity prices increase 30% across all hours',
        'modify': lambda prices, assets: ([p * 1.3 for p in prices], assets),
    },
    {
        'name': 'Electrolyzer B Offline',
        'description': 'Electrolyzer Bank B goes down for maintenance',
        'modify': lambda prices, assets: (prices, [a for a in assets if a['asset_type'] == 'electrolyzer' and 'Bank B' not in a['name']] + [a for a in assets if a['asset_type'] != 'electrolyzer' or 'Bank B' in a['name'] and False] ),
        # Simpler: just filter out asset 22222222-...
    },
    {
        'name': 'Demand Surge +20%',
        'description': 'Contractual minimum output increases by 20%',
        'modify_params': {'min_daily_output_kg': 6000},  # up from 5000
    },
    {
        'name': 'Off-Peak Optimization',
        'description': 'What if we could shift 80% of production to hours where price < $35/MWh?',
        # This one just re-runs optimizer with relaxed ramp constraints
        'modify_params': {'max_ramp_rate': 15.0},  # allow faster ramping
    },
]
```

For each scenario: run optimizer with modified inputs, compare cost to baseline, store in `scenarios` table with `compared_to_baseline` showing the delta.

---

### 2D. Forecaster (Lower Priority — Build If Time Allows)

**File:** `services/modeling/src/forecaster.py`

If you have time, implement a simple forecast. If not, skip this — the optimizer is more impressive.

```python
from statsmodels.tsa.holtwinters import ExponentialSmoothing

def forecast_metric(historical_values: list[float], periods: int = 24) -> dict:
    """
    Simple exponential smoothing forecast.
    Returns: {'predictions': [{'time': ..., 'value': ..., 'lower_bound': ..., 'upper_bound': ...}]}
    """
    model = ExponentialSmoothing(historical_values, seasonal_periods=24, trend='add', seasonal='add')
    fitted = model.fit()
    forecast = fitted.forecast(periods)
    # Confidence: use fitted residuals std dev for bounds
    residual_std = fitted.resid.std()
    return {
        'predictions': [
            {'value': float(v), 'lower_bound': float(v - 1.96 * residual_std), 'upper_bound': float(v + 1.96 * residual_std)}
            for v in forecast
        ],
        'mae': float(abs(fitted.resid).mean()),
        'rmse': float((fitted.resid ** 2).mean() ** 0.5),
    }
```

**Dependencies:** `statsmodels`, `pandas`, `numpy`

---

### 2E. Model Runner

**File:** `services/modeling/src/runner.py`

Orchestrates the pipeline on a 60-second loop:

```python
def run_pipeline():
    conn = get_db_connection()
    facility_id = 'a1b2c3d4-e5f6-7890-abcd-ef1234567890'
    
    # Step 1: Assemble features
    features = assemble_features(conn, facility_id, hours_back=48)
    print(f"📊 Assembled {len(features)} hourly feature rows")
    
    # Step 2: Get electricity prices for next 24 hours (use recent pattern if no forecast)
    prices = get_price_forecast(conn, hours=24)
    print(f"💰 Price forecast: min=${min(prices):.1f}, max=${max(prices):.1f}/MWh")
    
    # Step 3: Get asset info
    assets = get_assets(conn, facility_id)
    
    # Step 4: Run optimizer
    result = optimize_production(prices, assets)
    save_optimization_result(conn, facility_id, result)
    print(f"⚡ Optimized: ${result['objective_value']:.0f} cost, ${result['savings_vs_baseline']:.0f} savings vs baseline")
    
    # Step 5: Run scenarios
    for scenario in run_all_scenarios(prices, assets, result):
        save_scenario(conn, facility_id, scenario)
        print(f"📋 Scenario '{scenario['name']}': ${scenario['cost_delta']:+.0f} vs baseline")
    
    # Step 6 (optional): Run forecaster
    # forecast = forecast_production(features)
    # save_forecast(conn, facility_id, forecast)
    
    conn.close()

# Main loop
while True:
    try:
        run_pipeline()
    except Exception as e:
        print(f"❌ Pipeline error: {e}")
        traceback.print_exc()
    time.sleep(60)
```

**Dockerfile:** `python:3.11-slim`, install `PuLP pandas psycopg2-binary numpy` (add `statsmodels` only if building forecaster)

**Docker-compose:** The `modeling` service is already defined in docker-compose.yml. Just make sure it builds.

---

### 2F. GraphQL API (TypeScript/Node.js)

**File:** `services/api/src/`

Use Apollo Server 4 + pg driver. Keep it simple — no ORM.

**package.json dependencies:**
```json
{
    "@apollo/server": "^4.9.0",
    "graphql": "^16.8.0",
    "pg": "^8.11.3",
    "dotenv": "^16.3.1"
}
```

**Schema — keep it focused on what the dashboard needs:**

```graphql
type Query {
    facility(id: ID!): Facility
    latestSensorReadings(facilityId: ID!, limit: Int = 50): [SensorReading!]!
    sensorTimeSeries(facilityId: ID!, metricName: String!, hoursBack: Int = 2): [SensorReading!]!
    electricityPrices(region: String = "ERCOT", hoursBack: Int = 24): [ElectricityPrice!]!
    currentWeather: WeatherData
    latestOptimization(facilityId: ID!): OptimizationResult
    scenarios(facilityId: ID!): [Scenario!]!
    dashboardSummary(facilityId: ID!): DashboardSummary!
}

type Facility {
    id: ID!
    name: String!
    facilityType: String!
    location: String
    capacityMw: Float
    assets: [Asset!]!
}

type Asset {
    id: ID!
    name: String!
    assetType: String!
    maxCapacity: Float
    minCapacity: Float
    efficiency: Float
    status: String
}

type SensorReading {
    time: String!
    facilityId: ID!
    assetId: ID!
    metricName: String!
    value: Float!
    unit: String!
    quality: String
}

type ElectricityPrice {
    time: String!
    region: String!
    pricePerMwh: Float!
    priceType: String
}

type WeatherData {
    time: String!
    temperatureC: Float
    windSpeedMs: Float
    solarIrradianceWm2: Float
    humidityPct: Float
}

type OptimizationResult {
    id: ID!
    createdAt: String!
    optimizationType: String!
    objectiveValue: Float
    savingsVsBaseline: Float
    schedule: JSON
    constraintsApplied: JSON
}

type Scenario {
    id: ID!
    scenarioName: String!
    parameters: JSON
    resultSummary: JSON
    comparedToBaseline: JSON
}

type DashboardSummary {
    facilityName: String!
    currentOutputKgH: Float
    currentPowerConsumptionKw: Float
    currentElectricityPriceMwh: Float
    currentEfficiencyPct: Float
    optimizedSavings24h: Float
    scenarioCount: Int
    lastModelRun: String
}

scalar JSON
```

**DashboardSummary resolver — this is the most important one:**
```sql
-- Current output (last 5 min avg)
SELECT AVG(value) FROM sensor_readings 
WHERE facility_id = $1 AND metric_name = 'output_rate' AND time > NOW() - INTERVAL '5 minutes';

-- Current power (last 5 min avg)
SELECT AVG(value) FROM sensor_readings 
WHERE facility_id = $1 AND metric_name = 'power_consumption' AND time > NOW() - INTERVAL '5 minutes';

-- Current electricity price (most recent)
SELECT price_per_mwh FROM electricity_prices 
WHERE region = 'ERCOT' ORDER BY time DESC LIMIT 1;

-- Latest optimization savings
SELECT savings_vs_baseline FROM optimization_results 
WHERE facility_id = $1 ORDER BY created_at DESC LIMIT 1;

-- Scenario count
SELECT COUNT(*) FROM scenarios WHERE facility_id = $1;
```

**Use `graphql-scalars` or custom JSON scalar** for the JSONB fields. Don't try to parse every nested structure into GraphQL types — `JSON` scalar is fine for a prototype.

**Dockerfile:** Multi-stage build (same pattern as ingestion service).

**Test that it works:** Visit `http://localhost:4000/graphql` and run:
```graphql
{
  dashboardSummary(facilityId: "a1b2c3d4-e5f6-7890-abcd-ef1234567890") {
    facilityName
    currentOutputKgH
    currentElectricityPriceMwh
    optimizedSavings24h
    scenarioCount
  }
}
```

---

## PHASE 3 — POLISH & PACKAGE (Friday Morning)

### 3A. React Dashboard (Keep It Simple)

**Only build this if Phase 2 is fully working.** A GraphQL playground demo is good enough without it.

Use Vite + React + TypeScript + Recharts + Apollo Client.

**4 panels, single page:**

1. **Status Bar** — Facility name, current time, "Last optimization: X seconds ago"

2. **Real-Time Metrics** — 3 big numbers: Current Output (kg/h), Power Consumption (kW), Electricity Price ($/MWh). Color-code the price: green <$30, yellow $30-60, red >$60. Auto-refresh every 10 seconds via Apollo polling.

3. **Optimization Result** — The big number: "Projected 24h Savings: $X,XXX". Below it: a bar chart showing hourly production schedule (optimized) vs. baseline (flat line). Overlay electricity price as a line.

4. **Scenarios** — Cards for each scenario. Each shows: scenario name, cost delta vs. baseline, one-line recommendation. Color-code: green = saves money, red = costs more.

**Styling:** Dark background (#0B0F1A), monospace for numbers (JetBrains Mono), clean cards with subtle borders. Match the architecture diagrams we already created.

**Dockerfile:** Multi-stage build with nginx to serve the built React app.

### 3B. README.md

Write a clean README with:
- One-paragraph description
- Architecture diagram (screenshot from the HTML diagrams we have)
- Tech stack list
- `docker-compose up --build` quick start
- What each service does (2 sentences each)
- Key design decisions (3-4 bullets)
- Screenshots of the dashboard or GraphQL playground

### 3C. Record Demo (Loom — 3 minutes max)

1. Show architecture diagram (10 sec)
2. `docker-compose up` — point out the services starting (20 sec)
3. Show sensor data flowing in TimescaleDB (20 sec)
4. Show electricity prices with peak/off-peak pattern (20 sec)
5. Show optimizer output: "Savings: $X,XXX" (30 sec — this is the climax)
6. Show scenario comparison (20 sec)
7. Show dashboard or GraphQL playground (30 sec)
8. Quick repo tour: "Here's the ingestion service, here's the optimizer" (30 sec)

### 3D. Email Draft

Subject: CVector Prototype — Built to Prepare

> Hi [Name],
>
> To prepare for our conversation, I built a working prototype that mirrors CVector's architecture — MQTT sensor ingestion, time-series storage with TimescaleDB, real-time electricity price fusion, LP production optimization, and scenario analysis, all served through a GraphQL API.
>
> The optimizer finds ~$2,400/day in savings by shifting hydrogen production to off-peak electricity hours — which is the core CVector value proposition.
>
> GitHub: [link]
> 3-min demo: [Loom link]
>
> Excited to discuss the architecture decisions and how this maps to what you're building.
>
> Best,
> [Name]

---

## THURSDAY BUILD ORDER (follow exactly)

1. `services/modeling/src/feature_assembly.py` — get fusion working, test with a SQL query
2. `services/modeling/src/optimizer.py` — LP solver, test standalone with hardcoded prices
3. `services/modeling/src/scenario_engine.py` — run optimizer with modified inputs
4. `services/modeling/src/runner.py` + `services/modeling/src/db_writer.py` — orchestrate + save to DB
5. `services/modeling/Dockerfile` + `requirements.txt` — containerize
6. `docker-compose up` — verify modeling service writes to optimization_results and scenarios tables
7. `services/api/` — full GraphQL API service
8. Test everything end-to-end: sensor data → DB → model → results → GraphQL

**If it's 8pm and the API isn't done yet:** Skip the React dashboard entirely. GraphQL playground is your demo. Write the README and record the Loom Friday morning.

**If everything is working by 6pm:** Build the React dashboard Thursday evening.

---

## TECHNICAL REMINDERS

- **Facility ID everywhere:** `a1b2c3d4-e5f6-7890-abcd-ef1234567890`
- **All timestamps:** UTC, timezone-aware, ISO8601
- **Database connection:** `postgresql://cvector:cvector_dev@timescaledb:5432/cvector` (inside Docker network) or `postgresql://cvector:cvector_dev@localhost:5432/cvector` (from host)
- **TimescaleDB functions:** Use `time_bucket('1 hour', time)` for aggregation — it's a key talking point
- **Docker networking:** Services reference each other by service name (e.g., `timescaledb`, `mqtt`)
- **Python DB driver:** `psycopg2-binary` (not `psycopg2` which needs compilation)
- **Error handling:** Wrap everything in try/except with logging. Services must not crash on transient DB errors.