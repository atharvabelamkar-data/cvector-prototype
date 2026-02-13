"""
Feature Assembly — Data Fusion for Modeling

Merges operational sensor data with market context (electricity prices, weather)
into hourly-aligned, model-ready features.

This is CVector's "fusion" layer — combining real-time plant operations with
external economic signals to enable optimization.
"""

import psycopg2
import pandas as pd
from datetime import datetime, timezone, timedelta
from typing import Optional


def assemble_features(
    db_conn,
    facility_id: str,
    hours_back: int = 48
) -> pd.DataFrame:
    """
    Query and merge operational + market data into hourly feature buckets.

    Uses TimescaleDB's time_bucket function for efficient hourly aggregation.

    Args:
        db_conn: psycopg2 connection object
        facility_id: UUID of the facility
        hours_back: How many hours of historical data to fetch

    Returns:
        pandas DataFrame with columns:
        - hour (datetime)
        - avg_power_consumption_kw
        - avg_output_kg_h
        - avg_temperature_c
        - avg_pressure_bar
        - electricity_price_mwh
        - ambient_temp_c
        - wind_speed_ms
        - solar_irradiance_wm2
    """

    print(f"📊 Assembling features for facility {facility_id} (last {hours_back} hours)")

    # ============================================
    # Step 1: Query sensor data with hourly aggregation
    # ============================================
    # Use TimescaleDB's time_bucket for efficient time-series aggregation
    sensor_query = """
        SELECT
            time_bucket('1 hour', time) AS hour,
            metric_name,
            AVG(value) as avg_value
        FROM sensor_readings
        WHERE facility_id = %s
            AND time > NOW() - INTERVAL '%s hours'
            AND quality = 'good'
        GROUP BY hour, metric_name
        ORDER BY hour;
    """

    cursor = db_conn.cursor()
    cursor.execute(sensor_query, (facility_id, hours_back))
    sensor_rows = cursor.fetchall()

    # Convert to DataFrame and pivot (metric_name becomes columns)
    if sensor_rows:
        sensor_df = pd.DataFrame(sensor_rows, columns=['hour', 'metric_name', 'avg_value'])
        sensor_pivot = sensor_df.pivot(index='hour', columns='metric_name', values='avg_value')
        sensor_pivot = sensor_pivot.reset_index()
        print(f"   ✓ Loaded {len(sensor_pivot)} hourly sensor readings")
    else:
        print("   ⚠ No sensor data found")
        sensor_pivot = pd.DataFrame(columns=['hour'])

    # ============================================
    # Step 2: Query electricity prices
    # ============================================
    price_query = """
        SELECT
            time_bucket('1 hour', time) AS hour,
            AVG(price_per_mwh) as avg_price
        FROM electricity_prices
        WHERE region = 'ERCOT'
            AND time > NOW() - INTERVAL '%s hours'
        GROUP BY hour
        ORDER BY hour;
    """

    cursor.execute(price_query, (hours_back,))
    price_rows = cursor.fetchall()

    if price_rows:
        price_df = pd.DataFrame(price_rows, columns=['hour', 'electricity_price_mwh'])
        print(f"   ✓ Loaded {len(price_df)} hourly electricity prices")
    else:
        print("   ⚠ No electricity price data found")
        price_df = pd.DataFrame(columns=['hour', 'electricity_price_mwh'])

    # ============================================
    # Step 3: Query weather data
    # ============================================
    weather_query = """
        SELECT
            time_bucket('1 hour', time) AS hour,
            AVG(temperature_c) as avg_temp,
            AVG(wind_speed_ms) as avg_wind,
            AVG(solar_irradiance_wm2) as avg_solar
        FROM weather_data
        WHERE time > NOW() - INTERVAL '%s hours'
            AND forecast_horizon_hours = 0
        GROUP BY hour
        ORDER BY hour;
    """

    cursor.execute(weather_query, (hours_back,))
    weather_rows = cursor.fetchall()

    if weather_rows:
        weather_df = pd.DataFrame(
            weather_rows,
            columns=['hour', 'ambient_temp_c', 'wind_speed_ms', 'solar_irradiance_wm2']
        )
        print(f"   ✓ Loaded {len(weather_df)} hourly weather readings")
    else:
        print("   ⚠ No weather data found")
        weather_df = pd.DataFrame(columns=['hour', 'ambient_temp_c', 'wind_speed_ms', 'solar_irradiance_wm2'])

    cursor.close()

    # ============================================
    # Step 4: Merge everything on 'hour'
    # ============================================
    # Start with sensor data, then left join prices and weather
    features = sensor_pivot

    if not price_df.empty:
        features = features.merge(price_df, on='hour', how='left')

    if not weather_df.empty:
        features = features.merge(weather_df, on='hour', how='left')

    # ============================================
    # Step 5: Handle missing data
    # ============================================
    # Forward-fill missing market data (prices/weather change slowly)
    if 'electricity_price_mwh' in features.columns:
        features['electricity_price_mwh'] = features['electricity_price_mwh'].fillna(method='ffill')

    if 'ambient_temp_c' in features.columns:
        features['ambient_temp_c'] = features['ambient_temp_c'].fillna(method='ffill')

    if 'wind_speed_ms' in features.columns:
        features['wind_speed_ms'] = features['wind_speed_ms'].fillna(method='ffill')

    if 'solar_irradiance_wm2' in features.columns:
        features['solar_irradiance_wm2'] = features['solar_irradiance_wm2'].fillna(method='ffill')

    # ============================================
    # Step 6: Rename sensor columns for clarity
    # ============================================
    column_mapping = {
        'power_consumption': 'avg_power_consumption_kw',
        'output_rate': 'avg_output_kg_h',
        'temperature': 'avg_temperature_c',
        'pressure': 'avg_pressure_bar'
    }

    features = features.rename(columns=column_mapping)

    # ============================================
    # Step 7: Add derived features
    # ============================================
    # Energy cost per kg of output (if we have the data)
    if 'avg_power_consumption_kw' in features.columns and \
       'avg_output_kg_h' in features.columns and \
       'electricity_price_mwh' in features.columns:

        # Cost = (power_kw / 1000) * price_per_mwh / output_kg_h
        # This gives $/kg
        features['energy_cost_per_kg'] = (
            (features['avg_power_consumption_kw'] / 1000.0) *
            features['electricity_price_mwh'] /
            features['avg_output_kg_h'].replace(0, pd.NA)  # Avoid division by zero
        )

    print(f"✅ Feature assembly complete: {len(features)} hourly rows, {len(features.columns)} features")
    print(f"   Columns: {list(features.columns)}")

    return features


def get_latest_features(db_conn, facility_id: str, hours: int = 1) -> Optional[dict]:
    """
    Get the most recent hour's features as a dictionary.
    Useful for real-time dashboards.

    Returns:
        dict with latest values, or None if no data
    """
    features = assemble_features(db_conn, facility_id, hours_back=hours)

    if features.empty:
        return None

    latest = features.iloc[-1].to_dict()
    return latest
