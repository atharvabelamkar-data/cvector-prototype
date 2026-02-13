#!/usr/bin/env python3
"""
Sensor Simulator for CVector Prototype
Simulates a hydrogen production plant with realistic industrial sensor data.

Key Design:
- 5 assets (2 electrolyzers, compressor, cooling tower, water treatment)
- Each asset generates 2-4 metrics
- Realistic daily patterns (temperature cycles, correlated power/output)
- Occasional anomalies (2% of readings) to simulate real sensors
- Publishes to MQTT every 5 seconds
"""

import os
import time
import json
import random
import math
from datetime import datetime, timezone
from typing import Dict, Any
import paho.mqtt.client as mqtt

# Configuration from environment
MQTT_BROKER = os.getenv('MQTT_BROKER', 'localhost')
MQTT_PORT = int(os.getenv('MQTT_PORT', 1883))
PUBLISH_INTERVAL = int(os.getenv('PUBLISH_INTERVAL_SECONDS', 5))
FACILITY_ID = os.getenv('FACILITY_ID', 'a1b2c3d4-e5f6-7890-abcd-ef1234567890')

# Asset definitions (must match seed data in init.sql)
# Using actual UUIDs from database seed data
ASSETS = {
    '11111111-1111-1111-1111-111111111111': {
        'name': 'Electrolyzer Bank A',
        'type': 'electrolyzer',
        'max_capacity': 25.0,  # MW
        'min_capacity': 5.0,
        'efficiency': 0.72,
        'metrics': ['temperature', 'pressure', 'power_consumption', 'output_rate']
    },
    '22222222-2222-2222-2222-222222222222': {
        'name': 'Electrolyzer Bank B',
        'type': 'electrolyzer',
        'max_capacity': 25.0,
        'min_capacity': 5.0,
        'efficiency': 0.70,
        'metrics': ['temperature', 'pressure', 'power_consumption', 'output_rate']
    },
    '33333333-3333-3333-3333-333333333333': {
        'name': 'Compressor Unit 1',
        'type': 'compressor',
        'max_capacity': 10.0,
        'min_capacity': 2.0,
        'efficiency': 0.85,
        'metrics': ['temperature', 'pressure', 'power_consumption']
    },
    '44444444-4444-4444-4444-444444444444': {
        'name': 'Cooling Tower',
        'type': 'cooling_tower',
        'max_capacity': 15.0,
        'min_capacity': 3.0,
        'efficiency': 0.90,
        'metrics': ['temperature', 'flow_rate', 'power_consumption']
    },
    '55555555-5555-5555-5555-555555555555': {
        'name': 'Water Treatment',
        'type': 'water_treatment',
        'max_capacity': 8.0,
        'min_capacity': 1.0,
        'efficiency': 0.95,
        'metrics': ['flow_rate', 'power_consumption', 'ph_level']
    }
}

# State tracking (for realistic time-series patterns)
state = {}

def init_state():
    """Initialize sensor state with starting values"""
    global state
    for asset_id, asset in ASSETS.items():
        state[asset_id] = {
            'temperature': 65.0 + random.uniform(-5, 5),
            'pressure': 30.0 + random.uniform(-5, 5),
            'power_consumption': asset['max_capacity'] * 0.6,  # Start at 60% capacity
            'output_rate': 0.0,  # Will be calculated based on power
            'flow_rate': asset.get('max_capacity', 5.0) * 0.5,
            'ph_level': 7.0 + random.uniform(-0.2, 0.2)
        }

def generate_metric_value(asset_id: str, metric: str, hour_of_day: float) -> Dict[str, Any]:
    """
    Generate realistic sensor value with daily patterns and noise.

    Patterns:
    - Temperature: Sinusoidal daily cycle (hotter in afternoon)
    - Pressure: Random walk with bounds
    - Power consumption: Base load + variation based on time of day
    - Output rate: Derived from power consumption and efficiency
    """
    global state
    asset = ASSETS[asset_id]
    current = state[asset_id]

    # 2% chance of anomaly (spike, dropout, drift)
    is_anomaly = random.random() < 0.02
    quality = 'good'

    if metric == 'temperature':
        # Daily sinusoidal pattern: cooler at night (4am), hotter in afternoon (2pm)
        daily_cycle = 10 * math.sin((hour_of_day - 4) * math.pi / 12)
        base_temp = 70.0 + daily_cycle
        noise = random.gauss(0, 2)
        value = current['temperature'] * 0.95 + (base_temp + noise) * 0.05

        if is_anomaly:
            value += random.choice([15, -10])  # Spike or drop
            quality = 'suspect'

        state[asset_id]['temperature'] = value
        return {'value': round(value, 2), 'unit': 'celsius', 'quality': quality}

    elif metric == 'pressure':
        # Random walk with bounds (25-40 bar typical for hydrogen production)
        change = random.gauss(0, 0.5)
        value = max(25.0, min(40.0, current['pressure'] + change))

        if is_anomaly:
            value = random.uniform(20, 45)  # Out of normal range
            quality = 'suspect'

        state[asset_id]['pressure'] = value
        return {'value': round(value, 2), 'unit': 'bar', 'quality': quality}

    elif metric == 'power_consumption':
        # Varies based on time of day (ramp up during day, reduce at night to save on higher prices)
        # This creates the economic optimization opportunity!
        time_factor = 0.8 + 0.3 * math.sin((hour_of_day - 6) * math.pi / 12)  # Peak mid-day
        target_power = asset['max_capacity'] * time_factor
        noise = random.gauss(0, asset['max_capacity'] * 0.02)
        value = current['power_consumption'] * 0.9 + target_power * 0.1 + noise
        value = max(asset['min_capacity'], min(asset['max_capacity'], value))

        if is_anomaly and random.random() < 0.5:  # 50% of anomalies affect power
            value *= random.uniform(0.7, 1.3)
            quality = 'suspect'

        state[asset_id]['power_consumption'] = value
        return {'value': round(value, 3), 'unit': 'kw', 'quality': quality}

    elif metric == 'output_rate':
        # Output is derived from power consumption and efficiency
        # For hydrogen: kg/hour = (Power in kW * efficiency) / 55 kWh/kg (typical for electrolysis)
        power = state[asset_id]['power_consumption']
        efficiency = asset['efficiency']
        value = (power * efficiency) / 55.0 * 1000  # kg/hour

        if is_anomaly:
            value *= random.uniform(0.5, 0.9)  # Efficiency drop
            quality = 'bad'

        state[asset_id]['output_rate'] = value
        return {'value': round(value, 2), 'unit': 'kg_per_hour', 'quality': quality}

    elif metric == 'flow_rate':
        # For cooling/water systems
        target = asset['max_capacity'] * (0.6 + 0.2 * math.sin(hour_of_day * math.pi / 12))
        noise = random.gauss(0, asset['max_capacity'] * 0.05)
        value = current['flow_rate'] * 0.95 + target * 0.05 + noise
        value = max(0, value)

        state[asset_id]['flow_rate'] = value
        return {'value': round(value, 2), 'unit': 'm3_per_hour', 'quality': quality}

    elif metric == 'ph_level':
        # Water pH should stay around 7.0 (neutral)
        change = random.gauss(0, 0.05)
        value = max(6.5, min(7.5, current['ph_level'] + change))

        if is_anomaly:
            value = random.uniform(6.0, 8.0)
            quality = 'suspect'

        state[asset_id]['ph_level'] = value
        return {'value': round(value, 2), 'unit': 'ph', 'quality': quality}

    else:
        return {'value': 0.0, 'unit': 'unknown', 'quality': 'good'}

def on_connect(client, userdata, flags, rc):
    """MQTT connection callback"""
    if rc == 0:
        print(f"✓ Connected to MQTT broker at {MQTT_BROKER}:{MQTT_PORT}")
    else:
        print(f"✗ Failed to connect to MQTT broker, return code {rc}")

def publish_sensor_data(client: mqtt.Client):
    """Generate and publish sensor data for all assets"""
    now = datetime.now(timezone.utc)
    hour_of_day = now.hour + now.minute / 60.0

    for asset_id, asset in ASSETS.items():
        for metric in asset['metrics']:
            metric_data = generate_metric_value(asset_id, metric, hour_of_day)

            topic = f"cvector/{FACILITY_ID}/sensors/{asset_id}/{metric}"
            payload = {
                'facility_id': FACILITY_ID,
                'asset_id': asset_id,
                'metric_name': metric,
                'value': metric_data['value'],
                'unit': metric_data['unit'],
                'quality': metric_data['quality'],
                'timestamp': now.isoformat()
            }

            result = client.publish(topic, json.dumps(payload), qos=1)

            if result.rc == mqtt.MQTT_ERR_SUCCESS:
                if random.random() < 0.01:  # Log 1% of messages
                    print(f"📡 {asset['name']} | {metric}={metric_data['value']}{metric_data['unit']}")

def main():
    """Main simulator loop"""
    print("=" * 60)
    print("CVector Sensor Simulator")
    print("=" * 60)
    print(f"MQTT Broker: {MQTT_BROKER}:{MQTT_PORT}")
    print(f"Facility ID: {FACILITY_ID}")
    print(f"Publish Interval: {PUBLISH_INTERVAL} seconds")
    print(f"Assets: {len(ASSETS)}")
    print("=" * 60)

    init_state()

    client = mqtt.Client(client_id=f"sensor-simulator-{FACILITY_ID}")
    client.on_connect = on_connect

    try:
        client.connect(MQTT_BROKER, MQTT_PORT, keepalive=60)
        client.loop_start()
        time.sleep(2)

        print("\n🚀 Starting sensor simulation...\n")

        message_count = 0
        while True:
            publish_sensor_data(client)
            message_count += len(ASSETS) * sum(len(a['metrics']) for a in ASSETS.values())

            if message_count % (6 * sum(len(a['metrics']) for a in ASSETS.values())) == 0:
                print(f"📊 Stats: {message_count} messages published")

            time.sleep(PUBLISH_INTERVAL)

    except KeyboardInterrupt:
        print("\n\n✓ Shutting down sensor simulator...")
        client.loop_stop()
        client.disconnect()
    except Exception as e:
        print(f"\n✗ Error: {e}")
        client.loop_stop()
        client.disconnect()
        raise

if __name__ == '__main__':
    main()
