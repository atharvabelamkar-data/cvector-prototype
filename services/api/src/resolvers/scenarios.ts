/**
 * Scenario Resolvers
 */

import { Pool } from 'pg';

export async function scenarios(
  _: any,
  { facilityId }: { facilityId: string },
  { db }: { db: Pool }
) {
  const result = await db.query(`
    SELECT
      id,
      scenario_name,
      parameters,
      result_summary,
      compared_to_baseline,
      created_at
    FROM scenarios
    WHERE facility_id = $1
    ORDER BY created_at DESC
    LIMIT 10
  `, [facilityId]);

  return result.rows.map(row => ({
    id: row.id,
    scenarioName: row.scenario_name,
    parameters: row.parameters,
    resultSummary: row.result_summary,
    comparedToBaseline: row.compared_to_baseline,
    createdAt: row.created_at?.toISOString()
  }));
}

export async function electricityPrices(
  _: any,
  { region = 'ERCOT', hoursBack = 24 }: { region?: string; hoursBack?: number },
  { db }: { db: Pool }
) {
  const result = await db.query(`
    SELECT time, region, price_per_mwh, price_type
    FROM electricity_prices
    WHERE region = $1
      AND time > NOW() - INTERVAL '${hoursBack} hours'
    ORDER BY time DESC
    LIMIT 100
  `, [region]);

  return result.rows.map(row => ({
    time: row.time?.toISOString(),
    region: row.region,
    pricePerMwh: row.price_per_mwh,
    priceType: row.price_type
  }));
}
