/**
 * Optimization Resolvers
 */

import { Pool } from 'pg';

export async function latestOptimization(
  _: any,
  { facilityId }: { facilityId: string },
  { db }: { db: Pool }
) {
  const result = await db.query(`
    SELECT
      id,
      created_at,
      optimization_type,
      objective_value,
      savings_vs_baseline,
      schedule,
      constraints_applied
    FROM optimization_results
    WHERE facility_id = $1
    ORDER BY created_at DESC
    LIMIT 1
  `, [facilityId]);

  if (result.rows.length === 0) {
    return null;
  }

  const row = result.rows[0];

  return {
    id: row.id,
    createdAt: row.created_at?.toISOString(),
    optimizationType: row.optimization_type,
    objectiveValue: row.objective_value,
    savingsVsBaseline: row.savings_vs_baseline,
    schedule: row.schedule,
    constraintsApplied: row.constraints_applied
  };
}
