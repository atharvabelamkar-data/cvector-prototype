/**
 * Dashboard Resolver
 *
 * THE CRITICAL QUERY - dashboardSummary returns the optimization savings number
 */

import { Pool } from 'pg';

export async function dashboardSummary(
  _: any,
  { facilityId }: { facilityId: string },
  { db }: { db: Pool }
) {
  // Current output (last 5 min avg)
  const output = await db.query(`
    SELECT AVG(value) as avg_output
    FROM sensor_readings
    WHERE facility_id = $1 AND metric_name = 'output_rate'
      AND time > NOW() - INTERVAL '5 minutes'
  `, [facilityId]);

  // Current power (last 5 min avg)
  const power = await db.query(`
    SELECT AVG(value) as avg_power
    FROM sensor_readings
    WHERE facility_id = $1 AND metric_name = 'power_consumption'
      AND time > NOW() - INTERVAL '5 minutes'
  `, [facilityId]);

  // Current electricity price
  const price = await db.query(`
    SELECT price_per_mwh FROM electricity_prices
    WHERE region = 'ERCOT' ORDER BY time DESC LIMIT 1
  `);

  // Latest optimization savings ⭐ THE DEMO NUMBER
  const opt = await db.query(`
    SELECT savings_vs_baseline, created_at
    FROM optimization_results
    WHERE facility_id = $1
    ORDER BY created_at DESC LIMIT 1
  `, [facilityId]);

  // Scenario count
  const scenarios = await db.query(`
    SELECT COUNT(*) as count FROM scenarios WHERE facility_id = $1
  `, [facilityId]);

  return {
    facilityName: "Green Hydrogen Plant — Gulf Coast",
    currentOutputKgH: output.rows[0]?.avg_output || null,
    currentPowerConsumptionKw: power.rows[0]?.avg_power || null,
    currentElectricityPriceMwh: price.rows[0]?.price_per_mwh || null,
    currentEfficiencyPct: null,
    optimizedSavings24h: opt.rows[0]?.savings_vs_baseline || null,  // ⭐ THE NUMBER
    scenarioCount: parseInt(scenarios.rows[0]?.count || '0'),
    lastModelRun: opt.rows[0]?.created_at?.toISOString() || null,
  };
}
