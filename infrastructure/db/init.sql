-- ============================================
-- CVector Prototype - Database Schema
-- ============================================
-- This schema mirrors CVector's architecture:
-- 1. Relational metadata (facilities, assets)
-- 2. Time-series operational data (sensors)
-- 3. Time-series market data (electricity, weather)
-- 4. Model outputs (forecasts, optimization, scenarios)
-- ============================================

-- Enable TimescaleDB extension for time-series optimization
CREATE EXTENSION IF NOT EXISTS timescaledb;

-- ============================================
-- RELATIONAL METADATA
-- ============================================

-- Facilities: Industrial plants (hydrogen, refineries, data centers, etc.)
CREATE TABLE facilities (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    name TEXT NOT NULL,
    facility_type TEXT NOT NULL,  -- 'hydrogen_plant', 'refinery', 'data_center', etc.
    location TEXT,
    latitude DOUBLE PRECISION,
    longitude DOUBLE PRECISION,
    capacity_mw DOUBLE PRECISION,
    created_at TIMESTAMPTZ DEFAULT NOW()
);

-- Assets: Equipment within a facility (electrolyzers, compressors, turbines, etc.)
CREATE TABLE assets (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    facility_id UUID REFERENCES facilities(id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    asset_type TEXT NOT NULL,     -- 'electrolyzer', 'compressor', 'cooling_tower', etc.
    max_capacity DOUBLE PRECISION,
    min_capacity DOUBLE PRECISION,
    efficiency DOUBLE PRECISION,  -- percentage (0-1)
    status TEXT DEFAULT 'online', -- 'online', 'maintenance', 'offline'
    created_at TIMESTAMPTZ DEFAULT NOW()
);

-- ============================================
-- TIME-SERIES OPERATIONAL DATA
-- ============================================

-- Sensor Readings: High-frequency telemetry from industrial equipment
-- This is the "operational reality" - what the plant is actually doing
CREATE TABLE sensor_readings (
    time TIMESTAMPTZ NOT NULL,
    facility_id UUID NOT NULL,
    asset_id UUID NOT NULL,
    metric_name TEXT NOT NULL,        -- 'temperature', 'pressure', 'power_consumption', 'output_rate'
    value DOUBLE PRECISION NOT NULL,
    unit TEXT NOT NULL,                -- 'celsius', 'bar', 'kw', 'kg_per_hour'
    quality TEXT DEFAULT 'good'        -- 'good', 'suspect', 'bad' (data quality flag)
);

-- Convert to TimescaleDB hypertable (auto-partitions by time for performance)
SELECT create_hypertable('sensor_readings', 'time');

-- Indexes for fast queries by facility/metric
CREATE INDEX idx_sensor_facility_metric ON sensor_readings (facility_id, metric_name, time DESC);
CREATE INDEX idx_sensor_asset ON sensor_readings (asset_id, time DESC);

-- Unique constraint for idempotency (prevents duplicate writes)
CREATE UNIQUE INDEX idx_sensor_readings_unique
ON sensor_readings (time, facility_id, asset_id, metric_name);

-- ============================================
-- TIME-SERIES MARKET DATA
-- ============================================

-- Electricity Prices: The "economic reality" - what energy costs moment-to-moment
-- This is what makes CVector valuable: fusing operational + economic data
CREATE TABLE electricity_prices (
    time TIMESTAMPTZ NOT NULL,
    region TEXT NOT NULL,              -- 'NYISO', 'ERCOT', 'PJM', 'CAISO'
    price_per_mwh DOUBLE PRECISION NOT NULL,
    price_type TEXT DEFAULT 'lmp'      -- 'lmp', 'da', 'rt' (locational marginal, day-ahead, real-time)
);

SELECT create_hypertable('electricity_prices', 'time');
CREATE INDEX idx_electricity_region_time ON electricity_prices (region, time DESC);
CREATE UNIQUE INDEX idx_electricity_unique ON electricity_prices (time, region);

-- Weather Data: Affects cooling efficiency, renewable output, etc.
CREATE TABLE weather_data (
    time TIMESTAMPTZ NOT NULL,
    latitude DOUBLE PRECISION NOT NULL,
    longitude DOUBLE PRECISION NOT NULL,
    temperature_c DOUBLE PRECISION,
    wind_speed_ms DOUBLE PRECISION,
    solar_irradiance_wm2 DOUBLE PRECISION,
    humidity_pct DOUBLE PRECISION,
    forecast_horizon_hours INTEGER DEFAULT 0  -- 0 = actual, >0 = forecast
);

SELECT create_hypertable('weather_data', 'time');
CREATE INDEX idx_weather_location_time ON weather_data (latitude, longitude, time DESC);
CREATE UNIQUE INDEX idx_weather_unique ON weather_data (time, latitude, longitude);

-- ============================================
-- MODEL OUTPUTS
-- ============================================

-- Forecasts: Time-series predictions (production, demand, prices, failures)
CREATE TABLE forecasts (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    created_at TIMESTAMPTZ DEFAULT NOW(),
    facility_id UUID NOT NULL REFERENCES facilities(id),
    model_type TEXT NOT NULL,          -- 'production', 'demand', 'price', 'failure'
    forecast_horizon_hours INTEGER NOT NULL,
    predictions JSONB NOT NULL,        -- array of {time, value, lower_bound, upper_bound}
    model_version TEXT,
    mae DOUBLE PRECISION,              -- mean absolute error (validation metric)
    rmse DOUBLE PRECISION              -- root mean squared error
);

CREATE INDEX idx_forecasts_facility ON forecasts (facility_id, created_at DESC);
CREATE INDEX idx_forecasts_type ON forecasts (model_type, created_at DESC);

-- Optimization Results: THE KILLER FEATURE - shows measurable $ savings
-- This is the LP solver output that demonstrates economic value
CREATE TABLE optimization_results (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    created_at TIMESTAMPTZ DEFAULT NOW(),
    facility_id UUID NOT NULL REFERENCES facilities(id),
    optimization_type TEXT NOT NULL,   -- 'production_schedule', 'power_procurement', 'dispatch'
    time_horizon_hours INTEGER NOT NULL,
    objective_value DOUBLE PRECISION,  -- optimized total cost or profit
    schedule JSONB NOT NULL,           -- array of {time, asset_id, setpoint, action}
    constraints_applied JSONB,         -- what constraints were active
    savings_vs_baseline DOUBLE PRECISION  -- ← THE NUMBER THAT MATTERS ($$ saved)
);

CREATE INDEX idx_optimization_facility ON optimization_results (facility_id, created_at DESC);

-- Scenarios: What-if analyses (price spike, equipment failure, demand surge)
CREATE TABLE scenarios (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    created_at TIMESTAMPTZ DEFAULT NOW(),
    facility_id UUID NOT NULL REFERENCES facilities(id),
    scenario_name TEXT NOT NULL,
    parameters JSONB NOT NULL,         -- {electricity_price_delta: +20%, capacity_change: -10MW}
    result_summary JSONB NOT NULL,     -- {total_cost, total_revenue, margin, risk_score}
    compared_to_baseline JSONB         -- {cost_delta, margin_delta, risk_delta}
);

CREATE INDEX idx_scenarios_facility ON scenarios (facility_id, created_at DESC);

-- ============================================
-- SEED DATA - Demo Facility
-- ============================================

-- Insert a demo hydrogen production plant in Houston, TX
INSERT INTO facilities (id, name, facility_type, location, latitude, longitude, capacity_mw)
VALUES (
    'a1b2c3d4-e5f6-7890-abcd-ef1234567890',
    'Green Hydrogen Plant — Gulf Coast',
    'hydrogen_plant',
    'Houston, TX',
    29.7604,
    -95.3698,
    50.0
);

-- Insert assets for the hydrogen plant with specific UUIDs
-- Two electrolyzers (main production units), compressor, cooling, water treatment
INSERT INTO assets (id, facility_id, name, asset_type, max_capacity, min_capacity, efficiency, status) VALUES
('11111111-1111-1111-1111-111111111111', 'a1b2c3d4-e5f6-7890-abcd-ef1234567890', 'Electrolyzer Bank A', 'electrolyzer', 25.0, 5.0, 0.72, 'online'),
('22222222-2222-2222-2222-222222222222', 'a1b2c3d4-e5f6-7890-abcd-ef1234567890', 'Electrolyzer Bank B', 'electrolyzer', 25.0, 5.0, 0.70, 'online'),
('33333333-3333-3333-3333-333333333333', 'a1b2c3d4-e5f6-7890-abcd-ef1234567890', 'Compressor Unit 1', 'compressor', 10.0, 2.0, 0.85, 'online'),
('44444444-4444-4444-4444-444444444444', 'a1b2c3d4-e5f6-7890-abcd-ef1234567890', 'Cooling Tower', 'cooling_tower', 15.0, 3.0, 0.90, 'online'),
('55555555-5555-5555-5555-555555555555', 'a1b2c3d4-e5f6-7890-abcd-ef1234567890', 'Water Treatment', 'water_treatment', 8.0, 1.0, 0.95, 'online');

-- ============================================
-- COMMENTS FOR INTERVIEW DISCUSSION
-- ============================================

COMMENT ON TABLE sensor_readings IS 'High-frequency operational telemetry (5-second intervals). TimescaleDB hypertable for automatic time-based partitioning and compression.';
COMMENT ON TABLE electricity_prices IS 'Market context - real-time energy costs. Critical for economic optimization decisions.';
COMMENT ON TABLE optimization_results IS 'LP solver outputs showing measurable cost savings. This is the core value proposition.';
COMMENT ON INDEX idx_sensor_readings_unique IS 'Idempotency constraint - prevents duplicate MQTT message writes during ingestion.';
