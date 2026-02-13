"""
Database Helper Functions

Read/write functions for the modeling pipeline:
- Get assets and prices (inputs for optimizer)
- Save optimization results and scenarios (outputs)
"""

import psycopg2
import json
from typing import List, Dict, Any
from datetime import datetime, timezone


def get_assets(db_conn, facility_id: str) -> List[Dict[str, Any]]:
    """
    Query assets table to get all active assets for a facility.

    Returns list of dicts with keys: id, name, asset_type, max_capacity, min_capacity, efficiency
    """
    query = """
        SELECT
            id,
            name,
            asset_type,
            max_capacity,
            min_capacity,
            efficiency
        FROM assets
        WHERE facility_id = %s
            AND status = 'online'
        ORDER BY name;
    """

    cursor = db_conn.cursor()
    cursor.execute(query, (facility_id,))
    rows = cursor.fetchall()
    cursor.close()

    assets = []
    for row in rows:
        assets.append({
            'id': str(row[0]),
            'name': row[1],
            'asset_type': row[2],
            'max_capacity': float(row[3]),
            'min_capacity': float(row[4]),
            'efficiency': float(row[5])
        })

    print(f"   📦 Loaded {len(assets)} assets from database")
    return assets


def get_price_forecast(db_conn, hours: int = 24, region: str = 'ERCOT') -> List[float]:
    """
    Get electricity price forecast for the next N hours.

    For demo purposes, we use the most recent 24 hours of historical prices
    as a proxy for forecasted prices. In production, this would call a
    forecasting service.

    Returns list of hourly prices ($/MWh)
    """
    query = """
        SELECT price_per_mwh
        FROM electricity_prices
        WHERE region = %s
        ORDER BY time DESC
        LIMIT %s;
    """

    cursor = db_conn.cursor()
    cursor.execute(query, (region, hours))
    rows = cursor.fetchall()
    cursor.close()

    if not rows:
        raise Exception(f"No electricity price data found for region {region}")

    # Reverse to get chronological order (oldest to newest)
    prices = [float(row[0]) for row in reversed(rows)]

    # Pad if we got fewer than requested hours
    while len(prices) < hours:
        prices.append(prices[-1] if prices else 35.0)  # Use last price or default

    # Trim if we got more than requested
    prices = prices[:hours]

    print(f"   💵 Loaded {len(prices)} hourly prices: min=${min(prices):.1f}, max=${max(prices):.1f}/MWh")
    return prices


def save_optimization_result(
    db_conn,
    facility_id: str,
    result: Dict[str, Any]
) -> str:
    """
    Save optimization result to database.

    Returns the UUID of the inserted record.
    """
    query = """
        INSERT INTO optimization_results (
            facility_id,
            optimization_type,
            time_horizon_hours,
            objective_value,
            schedule,
            constraints_applied,
            savings_vs_baseline
        ) VALUES (%s, %s, %s, %s, %s, %s, %s)
        RETURNING id;
    """

    cursor = db_conn.cursor()
    cursor.execute(query, (
        facility_id,
        'production_schedule',
        24,
        result['objective_value'],
        json.dumps(result['schedule']),
        json.dumps(result['constraints_applied']),
        result['savings_vs_baseline']
    ))

    result_id = cursor.fetchone()[0]
    cursor.close()

    print(f"   💾 Saved optimization result: {result_id}")
    return str(result_id)


def save_scenarios(
    db_conn,
    facility_id: str,
    scenarios: List[Dict[str, Any]]
) -> int:
    """
    Save scenario analysis results to database.

    Returns the number of scenarios saved.
    """
    query = """
        INSERT INTO scenarios (
            facility_id,
            scenario_name,
            parameters,
            result_summary,
            compared_to_baseline
        ) VALUES (%s, %s, %s, %s, %s);
    """

    cursor = db_conn.cursor()

    for scenario in scenarios:
        cursor.execute(query, (
            facility_id,
            scenario['scenario_name'],
            json.dumps(scenario.get('parameters', {})),
            json.dumps(scenario.get('result_summary', {})),
            json.dumps(scenario.get('compared_to_baseline', {}))
        ))

    cursor.close()

    print(f"   💾 Saved {len(scenarios)} scenarios")
    return len(scenarios)


def get_latest_optimization_result(db_conn, facility_id: str) -> Dict[str, Any]:
    """
    Retrieve the most recent optimization result for a facility.

    Returns dict with optimization result data, or None if not found.
    """
    query = """
        SELECT
            id,
            created_at,
            optimization_type,
            objective_value,
            savings_vs_baseline,
            schedule,
            constraints_applied
        FROM optimization_results
        WHERE facility_id = %s
        ORDER BY created_at DESC
        LIMIT 1;
    """

    cursor = db_conn.cursor()
    cursor.execute(query, (facility_id,))
    row = cursor.fetchone()
    cursor.close()

    if not row:
        return None

    return {
        'id': str(row[0]),
        'created_at': row[1].isoformat() if row[1] else None,
        'optimization_type': row[2],
        'objective_value': float(row[3]) if row[3] else None,
        'savings_vs_baseline': float(row[4]) if row[4] else None,
        'schedule': row[5],  # Already JSON
        'constraints_applied': row[6]  # Already JSON
    }


def get_facility_info(db_conn, facility_id: str) -> Dict[str, Any]:
    """
    Get facility metadata.

    Returns dict with facility info, or None if not found.
    """
    query = """
        SELECT
            id,
            name,
            facility_type,
            location,
            capacity_mw
        FROM facilities
        WHERE id = %s;
    """

    cursor = db_conn.cursor()
    cursor.execute(query, (facility_id,))
    row = cursor.fetchone()
    cursor.close()

    if not row:
        return None

    return {
        'id': str(row[0]),
        'name': row[1],
        'facility_type': row[2],
        'location': row[3],
        'capacity_mw': float(row[4]) if row[4] else None
    }
