"""
Electricity Price Data Provider

NOTE: The EIA API v2 does not provide real-time RTO spot prices (LMP).
For production systems, CVector integrates with RTO-specific APIs (ERCOT, PJM, NYISO, etc.).

For this prototype, we generate realistic synthetic prices that demonstrate:
- Daily price patterns (peak/off-peak)
- Price spikes (grid stress events)
- Optimization opportunities

This demonstrates CVector's "market context" layer - economic data that drives optimization.
"""

from datetime import datetime, timezone, timedelta
from typing import List, Dict, Any
import random

def fetch_electricity_prices(region: str = 'ERCOT') -> List[Dict[str, Any]]:
    """
    Fetch electricity prices for a region.

    For this prototype, uses realistic synthetic data.
    Production systems would integrate with RTO-specific APIs:
    - ERCOT: https://www.ercot.com/mp/data-products/data-product-details?id=NP6-970-ER
    - PJM: https://dataminer2.pjm.com/
    - NYISO: https://www.nyiso.com/energy-market-operational-data

    Returns list of {time, price_per_mwh, region} dicts
    """
    print(f"📊 Generating realistic electricity price patterns for {region}")
    return _generate_synthetic_prices(region)

# Note: EIA API v2 does not provide RTO spot prices.
# Production implementations would use RTO-specific APIs (ERCOT, PJM, NYISO, etc.)

def _generate_synthetic_prices(region: str) -> List[Dict[str, Any]]:
    """
    Generate realistic synthetic electricity prices.

    Patterns:
    - Base price: $35/MWh (typical ERCOT average)
    - Daily cycle: higher 2-6pm ($40-60), lower at night ($25-35)
    - Random spikes: 5% chance of spike to $80-150/MWh (scarcity events)
    - Gentle drift over days

    This creates realistic optimization opportunities!
    """
    prices = []
    now = datetime.now(timezone.utc)

    # Generate last 48 hours + next 24 hours (for forecasting)
    for hours_offset in range(-48, 24):
        timestamp = now + timedelta(hours=hours_offset)
        hour_of_day = timestamp.hour

        # Base price with daily pattern
        # Peak: 2-6pm (hours 14-18), Trough: 2-6am (hours 2-6)
        if 14 <= hour_of_day <= 18:
            base_price = 45.0  # Afternoon peak (high demand, solar ramping down)
        elif 2 <= hour_of_day <= 6:
            base_price = 28.0  # Night trough (low demand, wind strong)
        elif 10 <= hour_of_day <= 13:
            base_price = 38.0  # Mid-day (high solar, moderate demand)
        else:
            base_price = 33.0  # Other hours

        # Add noise
        noise = random.gauss(0, 3)
        price = max(20.0, base_price + noise)

        # 5% chance of price spike (grid stress, supply shortage)
        if random.random() < 0.05:
            spike_multiplier = random.uniform(2.0, 4.0)
            price *= spike_multiplier
            print(f"⚡ Synthetic price spike: ${price:.2f}/MWh at {timestamp.strftime('%Y-%m-%d %H:%M')}")

        prices.append({
            'time': timestamp,
            'price_per_mwh': round(price, 2),
            'region': region,
            'price_type': 'synthetic'
        })

    return prices

def parse_prices_for_db(prices: List[Dict[str, Any]]) -> List[tuple]:
    """Convert price dicts to tuple format for database insertion"""
    return [
        (
            p['time'],
            p['region'],
            p['price_per_mwh'],
            p.get('price_type', 'lmp')
        )
        for p in prices
    ]
