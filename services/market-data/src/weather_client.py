"""
Weather Data Fetcher

Fetches weather forecasts from Open-Meteo API (free, no API key required).
Weather affects:
- Cooling system efficiency (temperature)
- Solar/wind renewable output (solar irradiance, wind speed)
- Equipment performance (humidity)

This is part of CVector's "market context" - environmental factors that impact operations.
"""

import requests
from datetime import datetime, timezone
from typing import List, Dict, Any

OPEN_METEO_URL = 'https://api.open-meteo.com/v1/forecast'

def fetch_weather(latitude: float, longitude: float) -> List[Dict[str, Any]]:
    """
    Fetch weather forecast from Open-Meteo API.

    Open-Meteo is free, open-source, and doesn't require an API key.
    Provides hourly forecasts for temperature, wind, solar, humidity.

    For Houston, TX (hydrogen plant location):
    - Latitude: 29.76
    - Longitude: -95.37
    """

    params = {
        'latitude': latitude,
        'longitude': longitude,
        'hourly': [
            'temperature_2m',       # Temperature at 2m height (°C)
            'relative_humidity_2m', # Relative humidity (%)
            'wind_speed_10m',       # Wind speed at 10m height (m/s)
            'direct_radiation',     # Direct solar irradiance (W/m²)
        ],
        'forecast_days': 2,  # 48-hour forecast
        'timezone': 'UTC'
    }

    try:
        response = requests.get(OPEN_METEO_URL, params=params, timeout=10)
        response.raise_for_status()

        data = response.json()

        if 'hourly' not in data:
            raise ValueError('Invalid response from Open-Meteo API')

        hourly = data['hourly']
        timestamps = hourly['time']
        temperatures = hourly['temperature_2m']
        humidities = hourly['relative_humidity_2m']
        wind_speeds = hourly['wind_speed_10m']
        solar_irradiances = hourly['direct_radiation']

        weather_data = []
        for i in range(len(timestamps)):
            # Calculate forecast horizon (hours from now)
            forecast_time = datetime.fromisoformat(timestamps[i]).replace(tzinfo=timezone.utc)
            now = datetime.now(timezone.utc)
            horizon_hours = int((forecast_time - now).total_seconds() / 3600)

            weather_data.append({
                'time': forecast_time,
                'latitude': latitude,
                'longitude': longitude,
                'temperature_c': temperatures[i],
                'humidity_pct': humidities[i],
                'wind_speed_ms': wind_speeds[i],
                'solar_irradiance_wm2': solar_irradiances[i],
                'forecast_horizon_hours': max(0, horizon_hours)  # 0 for current, >0 for forecast
            })

        print(f"✓ Fetched {len(weather_data)} weather forecast points from Open-Meteo")
        print(f"  Location: ({latitude}, {longitude})")
        print(f"  Current temp: {temperatures[0]}°C, Wind: {wind_speeds[0]} m/s")

        return weather_data

    except requests.exceptions.RequestException as e:
        print(f"❌ Failed to fetch weather data: {e}")
        # Return empty list - weather is nice-to-have, not critical
        return []
    except Exception as e:
        print(f"❌ Error processing weather data: {e}")
        return []

def parse_weather_for_db(weather_data: List[Dict[str, Any]]) -> List[tuple]:
    """Convert weather dicts to tuple format for database insertion"""
    return [
        (
            w['time'],
            w['latitude'],
            w['longitude'],
            w['temperature_c'],
            w['wind_speed_ms'],
            w['solar_irradiance_wm2'],
            w['humidity_pct'],
            w['forecast_horizon_hours']
        )
        for w in weather_data
    ]
