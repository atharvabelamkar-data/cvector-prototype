#!/usr/bin/env python3
"""
Market Data Fetcher - Main Orchestrator

Periodically fetches market context data:
1. Electricity prices (EIA API or synthetic fallback)
2. Weather forecasts (Open-Meteo API)

This demonstrates CVector's "market context" layer - the economic and environmental
data that gets fused with operational sensor data to enable optimization.
"""

import os
import time
import schedule
from datetime import datetime
from dotenv import load_dotenv

from eia_client import fetch_electricity_prices, parse_prices_for_db
from weather_client import fetch_weather, parse_weather_for_db
from db_writer import MarketDataWriter

# Load environment
load_dotenv()

DATABASE_URL = os.getenv('DATABASE_URL', 'postgresql://cvector:cvector_dev@localhost:5432/cvector')
FETCH_INTERVAL_SECONDS = int(os.getenv('FETCH_INTERVAL_SECONDS', 300))  # Default: 5 minutes

# Houston, TX coordinates (hydrogen plant location)
HOUSTON_LAT = 29.7604
HOUSTON_LON = -95.3698

class MarketDataFetcher:
    def __init__(self):
        self.db_writer = MarketDataWriter(DATABASE_URL)
        self.fetch_count = 0

    def fetch_all_market_data(self):
        """Fetch all market data sources and write to database"""
        print("\n" + "=" * 60)
        print(f"📡 MARKET DATA FETCH #{self.fetch_count + 1}")
        print(f"Timestamp: {datetime.now().isoformat()}")
        print("=" * 60)

        # Fetch electricity prices
        print("\n🔌 Fetching electricity prices...")
        try:
            prices = fetch_electricity_prices(region='ERCOT')
            if prices:
                price_tuples = parse_prices_for_db(prices)
                self.db_writer.insert_electricity_prices(price_tuples)

                # Show current price
                latest = self.db_writer.get_latest_electricity_price('ERCOT')
                if latest:
                    print(f"💰 Latest price: ${latest['price_per_mwh']:.2f}/MWh ({latest['price_type']})")
        except Exception as e:
            print(f"❌ Electricity price fetch failed: {e}")

        # Fetch weather data
        print("\n🌤️  Fetching weather forecast...")
        try:
            weather = fetch_weather(HOUSTON_LAT, HOUSTON_LON)
            if weather:
                weather_tuples = parse_weather_for_db(weather)
                self.db_writer.insert_weather_data(weather_tuples)
        except Exception as e:
            print(f"❌ Weather fetch failed: {e}")

        self.fetch_count += 1
        print("\n✅ Market data fetch complete")
        print("=" * 60 + "\n")

    def start(self):
        """Start the market data fetcher service"""
        print("\n" + "=" * 60)
        print("🚀 CVECTOR MARKET DATA FETCHER")
        print("=" * 60)
        print(f"Database: {DATABASE_URL.replace(':' + DATABASE_URL.split(':')[2].split('@')[0] + '@', ':****@')}")
        print(f"Fetch Interval: {FETCH_INTERVAL_SECONDS} seconds ({FETCH_INTERVAL_SECONDS / 60:.1f} minutes)")
        print(f"Location: Houston, TX ({HOUSTON_LAT}, {HOUSTON_LON})")
        print("=" * 60)

        # Connect to database
        if not self.db_writer.connect():
            print("❌ Failed to connect to database. Exiting.")
            return

        # Run first fetch immediately
        print("\n🔄 Running initial fetch...")
        self.fetch_all_market_data()

        # Schedule periodic fetches
        schedule.every(FETCH_INTERVAL_SECONDS).seconds.do(self.fetch_all_market_data)

        print(f"\n📅 Scheduled to fetch every {FETCH_INTERVAL_SECONDS} seconds")
        print("🔄 Service running. Press Ctrl+C to stop.\n")

        # Run scheduler loop
        try:
            while True:
                schedule.run_pending()
                time.sleep(1)
        except KeyboardInterrupt:
            print("\n\n🛑 Shutting down market data fetcher...")
            self.db_writer.close()
            print("✓ Service stopped\n")

if __name__ == '__main__':
    fetcher = MarketDataFetcher()
    fetcher.start()
