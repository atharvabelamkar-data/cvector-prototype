/**
 * OpenAI Integration — AI-powered scenario explanations
 *
 * Converts technical optimization results into natural language
 * explanations for facility managers and executives.
 */

import OpenAI from 'openai';

const openai = new OpenAI({
  apiKey: process.env.OPENAI_API_KEY,
});

export async function explainScenario(
  scenarioName: string,
  parameters: any,
  resultSummary: any,
  comparedToBaseline: any,
  baselineOptimization: { objective_value: number; savings_vs_baseline: number }
): Promise<string> {
  const prompt = `You are an expert energy economist explaining optimization results for a green hydrogen production facility on the Gulf Coast (ERCOT grid).

**Scenario:** ${scenarioName}
**Parameters:** ${JSON.stringify(parameters, null, 2)}

**Baseline Optimization (normal conditions):**
- Total energy cost: $${baselineOptimization.objective_value.toFixed(2)}
- Savings vs flat production: $${baselineOptimization.savings_vs_baseline.toFixed(2)}

**This Scenario's Results:**
- Total energy cost: $${resultSummary.total_cost?.toFixed(2) ?? 'N/A'}
- Savings vs flat production: $${resultSummary.savings_vs_baseline?.toFixed(2) ?? 'N/A'}
- Feasible: ${resultSummary.feasible ? 'Yes' : 'No'}

**Comparison to Normal Optimization:**
- Cost delta: $${comparedToBaseline.cost_delta?.toFixed(2) ?? 'N/A'} (${comparedToBaseline.cost_delta_pct?.toFixed(1) ?? 'N/A'}%)
- Savings delta: $${comparedToBaseline.savings_delta?.toFixed(2) ?? 'N/A'}
- System recommendation: ${comparedToBaseline.recommendation ?? 'N/A'}

Provide a 2-3 paragraph explanation in plain English that:
1. Describes what happens in this scenario and why it matters
2. Explains the economic impact (costs, savings, feasibility)
3. Provides actionable recommendations for plant operators

Use clear, concise language suitable for facility managers and executives. Focus on business impact and what actions to take. Do not use bullet points — write in flowing paragraphs.`;

  const response = await openai.chat.completions.create({
    model: 'gpt-4o-mini',
    messages: [{ role: 'user', content: prompt }],
    temperature: 0.7,
    max_tokens: 500,
  });

  return response.choices[0].message.content || 'Unable to generate explanation.';
}
