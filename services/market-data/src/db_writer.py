"""
Database Writer for Market Data

Writes electricity prices and weather data to PostgreSQL/TimescaleDB.
"""

import psycopg2
from psycopg2.extras import execute_values
from typing import List

class MarketDataWriter:
    def __init__(self, connection_string: str):
        self.connection_string = connection_string
        self.conn = None

    def connect(self):
        """Establish database connection"""
        try:
            self.conn = psycopg2.connect(self.connection_string)
            print("✓ Connected to database")
            return True
        except Exception as e:
            print(f"❌ Database connection failed: {e}")
            return False

    def insert_electricity_prices(self, prices: List[tuple]) -> int:
        """
        Insert electricity prices into database.

        ON CONFLICT DO UPDATE to handle overlapping time windows
        (e.g., if we fetch hourly and some times overlap)
        """
        if not prices:
            return 0

        query = """
            INSERT INTO electricity_prices (time, region, price_per_mwh, price_type)
            VALUES %s
            ON CONFLICT (time, region) DO UPDATE
            SET price_per_mwh = EXCLUDED.price_per_mwh,
                price_type = EXCLUDED.price_type
        """

        try:
            with self.conn.cursor() as cur:
                execute_values(cur, query, prices)
                self.conn.commit()
                print(f"✓ Inserted/updated {len(prices)} electricity price records")
                return len(prices)
        except Exception as e:
            self.conn.rollback()
            print(f"❌ Failed to insert electricity prices: {e}")
            return 0

    def insert_weather_data(self, weather_data: List[tuple]) -> int:
        """Insert weather forecast data into database"""
        if not weather_data:
            return 0

        query = """
            INSERT INTO weather_data (
                time, latitude, longitude, temperature_c,
                wind_speed_ms, solar_irradiance_wm2, humidity_pct, forecast_horizon_hours
            )
            VALUES %s
            ON CONFLICT (time, latitude, longitude) DO UPDATE
            SET temperature_c = EXCLUDED.temperature_c,
                wind_speed_ms = EXCLUDED.wind_speed_ms,
                solar_irradiance_wm2 = EXCLUDED.solar_irradiance_wm2,
                humidity_pct = EXCLUDED.humidity_pct,
                forecast_horizon_hours = EXCLUDED.forecast_horizon_hours
        """

        try:
            with self.conn.cursor() as cur:
                # Need to add unique constraint to weather_data table
                cur.execute("""
                    CREATE UNIQUE INDEX IF NOT EXISTS idx_weather_unique
                    ON weather_data (time, latitude, longitude)
                """)
                execute_values(cur, query, weather_data)
                self.conn.commit()
                print(f"✓ Inserted/updated {len(weather_data)} weather forecast records")
                return len(weather_data)
        except Exception as e:
            self.conn.rollback()
            print(f"❌ Failed to insert weather data: {e}")
            return 0

    def get_latest_electricity_price(self, region: str = 'ERCOT'):
        """Get the most recent electricity price (for logging/debugging)"""
        query = """
            SELECT time, price_per_mwh, price_type
            FROM electricity_prices
            WHERE region = %s
            ORDER BY time DESC
            LIMIT 1
        """

        try:
            with self.conn.cursor() as cur:
                cur.execute(query, (region,))
                result = cur.fetchone()
                if result:
                    return {
                        'time': result[0],
                        'price_per_mwh': result[1],
                        'price_type': result[2]
                    }
        except Exception as e:
            print(f"❌ Failed to query latest price: {e}")

        return None

    def close(self):
        """Close database connection"""
        if self.conn:
            self.conn.close()
            print("✓ Database connection closed")
