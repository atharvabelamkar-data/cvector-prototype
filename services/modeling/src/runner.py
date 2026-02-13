"""
Model Runner — Main Orchestrator

Runs the full modeling pipeline on a schedule:
1. Assemble features (operational + market data fusion)
2. Get electricity price forecast
3. Get facility assets
4. Run LP optimizer
5. Run scenario analyses
6. Save results to database

Runs every 60 seconds for demo purposes (production would be configurable).
"""

import os
import sys
import time
import schedule
import traceback
import psycopg2
from datetime import datetime, timezone

# Import our modeling modules
from feature_assembly import assemble_features
from optimizer import optimize_production, validate_optimizer_inputs
from scenario_engine import run_all_scenarios
from db_writer import (
    get_assets,
    get_price_forecast,
    save_optimization_result,
    save_scenarios,
    get_facility_info
)


# Configuration from environment
FACILITY_ID = os.getenv('FACILITY_ID', 'a1b2c3d4-e5f6-7890-abcd-ef1234567890')
DATABASE_URL = os.getenv('DATABASE_URL')
MODEL_RUN_INTERVAL_SECONDS = int(os.getenv('MODEL_RUN_INTERVAL_SECONDS', '60'))

# Optimization parameters
MIN_DAILY_OUTPUT_KG = 12000.0  # Contractual minimum hydrogen output
MAX_RAMP_RATE_MW = 5.0        # Equipment ramp rate constraint


def run_pipeline():
    """
    Execute the full modeling pipeline.

    This is the main function that runs on a schedule.
    """
    print("\n" + "="*80)
    print(f"🚀 Starting modeling pipeline run at {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M:%S UTC')}")
    print("="*80)

    conn = None

    try:
        # ============================================
        # Step 0: Connect to database
        # ============================================
        if not DATABASE_URL:
            raise Exception("DATABASE_URL environment variable not set")

        conn = psycopg2.connect(DATABASE_URL)
        print("✅ Connected to database")

        # Get facility info
        facility = get_facility_info(conn, FACILITY_ID)
        if facility:
            print(f"📍 Facility: {facility['name']} ({facility['location']})")
        else:
            print(f"⚠️  Facility {FACILITY_ID} not found in database")

        # ============================================
        # Step 1: Assemble features (data fusion)
        # ============================================
        print("\n📊 Step 1: Assembling features...")
        features = assemble_features(conn, FACILITY_ID, hours_back=48)

        if features.empty:
            print("   ⚠️  No feature data available, skipping this run")
            return

        print(f"   ✅ Assembled {len(features)} hourly feature rows")

        # ============================================
        # Step 2: Get electricity price forecast
        # ============================================
        print("\n💰 Step 2: Getting electricity price forecast...")
        prices = get_price_forecast(conn, hours=24, region='ERCOT')

        if not prices or len(prices) != 24:
            print(f"   ⚠️  Insufficient price data ({len(prices)} hours), skipping this run")
            return

        print(f"   ✅ Price range: ${min(prices):.1f} - ${max(prices):.1f}/MWh (avg: ${sum(prices)/len(prices):.1f})")

        # ============================================
        # Step 3: Get facility assets
        # ============================================
        print("\n🏭 Step 3: Loading facility assets...")
        assets = get_assets(conn, FACILITY_ID)

        if not assets:
            print("   ⚠️  No online assets found, skipping this run")
            return

        print(f"   ✅ Loaded {len(assets)} online assets:")
        for asset in assets:
            print(f"      • {asset['name']}: {asset['min_capacity']}-{asset['max_capacity']} MW ({asset['efficiency']*100:.0f}% efficient)")

        # ============================================
        # Step 4: Validate inputs
        # ============================================
        validate_optimizer_inputs(prices, assets)

        # ============================================
        # Step 5: Run LP optimizer ⭐
        # ============================================
        print("\n⚡ Step 4: Running LP optimizer...")
        result = optimize_production(
            electricity_prices=prices,
            assets=assets,
            min_daily_output_kg=MIN_DAILY_OUTPUT_KG,
            max_ramp_rate_mw=MAX_RAMP_RATE_MW
        )

        print(f"\n   ⭐⭐⭐ OPTIMIZATION COMPLETE ⭐⭐⭐")
        print(f"   💵 Optimized cost: ${result['objective_value']:.2f}")
        print(f"   💵 Baseline cost:  ${result['baseline_cost']:.2f}")
        print(f"   💰 SAVINGS:        ${result['savings_vs_baseline']:.2f} ({result['savings_percentage']:.1f}%)")
        print(f"   📅 This is ${result['savings_vs_baseline'] * 365:.0f}/year in energy cost savings!")

        # Save to database
        opt_id = save_optimization_result(conn, FACILITY_ID, result)
        print(f"   ✅ Saved optimization result: {opt_id}")

        # ============================================
        # Step 6: Run scenario analyses
        # ============================================
        print("\n🔬 Step 5: Running scenario analyses...")
        scenarios = run_all_scenarios(
            baseline_prices=prices,
            baseline_assets=assets,
            baseline_result=result,
            min_daily_output_kg=MIN_DAILY_OUTPUT_KG,
            max_ramp_rate_mw=MAX_RAMP_RATE_MW
        )

        if scenarios:
            save_scenarios(conn, FACILITY_ID, scenarios)
            print(f"   ✅ Saved {len(scenarios)} scenarios")

            # Show summary
            print("\n   📋 Scenario Summary:")
            for scenario in scenarios:
                if scenario['result_summary'].get('feasible', True):
                    delta = scenario['compared_to_baseline']['cost_delta']
                    print(f"      • {scenario['scenario_name']}: ${delta:+.0f} cost impact")
                else:
                    print(f"      • {scenario['scenario_name']}: INFEASIBLE")

        # ============================================
        # Step 7: Commit transaction
        # ============================================
        conn.commit()
        print("\n✅ Pipeline run complete! All results committed to database.")

    except Exception as e:
        print(f"\n❌ Pipeline error: {e}")
        print("\n🔍 Full traceback:")
        traceback.print_exc()

        if conn:
            conn.rollback()
            print("   ⚠️  Database transaction rolled back")

    finally:
        if conn:
            conn.close()

    print("="*80 + "\n")


def main():
    """
    Main entry point - sets up scheduled pipeline runs.
    """
    print("="*80)
    print("🚀 CVector Modeling Engine Starting")
    print("="*80)
    print(f"Facility ID: {FACILITY_ID}")
    print(f"Database: {DATABASE_URL[:50]}...")
    print(f"Run interval: {MODEL_RUN_INTERVAL_SECONDS} seconds")
    print(f"Min daily output: {MIN_DAILY_OUTPUT_KG} kg H₂")
    print(f"Max ramp rate: {MAX_RAMP_RATE_MW} MW/hour")
    print("="*80 + "\n")

    # Run immediately on startup
    print("🏃 Running initial pipeline execution...")
    run_pipeline()

    # Schedule regular runs
    print(f"\n⏰ Scheduling pipeline to run every {MODEL_RUN_INTERVAL_SECONDS} seconds...")
    schedule.every(MODEL_RUN_INTERVAL_SECONDS).seconds.do(run_pipeline)

    print("✅ Scheduler active. Press Ctrl+C to stop.\n")

    # Main loop
    try:
        while True:
            schedule.run_pending()
            time.sleep(1)
    except KeyboardInterrupt:
        print("\n\n⚠️  Received shutdown signal")
        print("👋 CVector Modeling Engine shutting down gracefully...")
        sys.exit(0)


if __name__ == '__main__':
    main()
