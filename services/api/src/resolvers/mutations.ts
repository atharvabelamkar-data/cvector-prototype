/**
 * Mutation Resolvers — AI Scenario Explanations
 */

import { Pool } from 'pg';
import { explainScenario } from '../lib/openai';

export async function explainScenarioMutation(
  _: any,
  { facilityId, scenarioName }: { facilityId: string; scenarioName: string },
  { db }: { db: Pool }
) {
  // Get latest scenario matching the name
  const scenarioResult = await db.query(`
    SELECT id, scenario_name, parameters, result_summary, compared_to_baseline, created_at
    FROM scenarios
    WHERE facility_id = $1 AND scenario_name = $2
    ORDER BY created_at DESC
    LIMIT 1
  `, [facilityId, scenarioName]);

  if (scenarioResult.rows.length === 0) {
    throw new Error(`No scenario found with name: ${scenarioName}`);
  }

  const scenario = scenarioResult.rows[0];

  // Get baseline optimization for comparison
  const baselineResult = await db.query(`
    SELECT objective_value, savings_vs_baseline
    FROM optimization_results
    WHERE facility_id = $1
    ORDER BY created_at DESC
    LIMIT 1
  `, [facilityId]);

  if (baselineResult.rows.length === 0) {
    throw new Error('No baseline optimization found. Wait for the modeling service to run.');
  }

  const baseline = baselineResult.rows[0];

  console.log(`🤖 Generating AI explanation for scenario: ${scenarioName}`);

  // Generate AI explanation
  const explanation = await explainScenario(
    scenario.scenario_name,
    scenario.parameters,
    scenario.result_summary,
    scenario.compared_to_baseline,
    baseline
  );

  console.log(`✅ AI explanation generated (${explanation.length} chars)`);

  return {
    scenarioName: scenario.scenario_name,
    explanation,
    data: {
      id: scenario.id,
      scenarioName: scenario.scenario_name,
      parameters: scenario.parameters,
      resultSummary: scenario.result_summary,
      comparedToBaseline: scenario.compared_to_baseline,
      createdAt: scenario.created_at?.toISOString(),
    },
  };
}
