"""
Scenario Engine — What-If Analysis

Runs multiple optimization scenarios with modified inputs to show:
- Sensitivity to price changes
- Impact of equipment failures
- Response to demand changes
- Risk analysis

This demonstrates CVector's feasibility analysis capabilities.
"""

from typing import List, Dict, Any
from copy import deepcopy
from optimizer import optimize_production


# ============================================
# Scenario Definitions
# ============================================

SCENARIOS = [
    {
        'name': 'Price Spike +30%',
        'description': 'Electricity prices increase 30% across all hours (grid stress event)',
        'modify_prices': lambda prices: [p * 1.3 for p in prices],
    },
    {
        'name': 'Price Drop -20%',
        'description': 'Electricity prices decrease 20% (high renewable generation)',
        'modify_prices': lambda prices: [p * 0.8 for p in prices],
    },
    {
        'name': 'Electrolyzer Offline',
        'description': 'Largest electrolyzer goes offline for maintenance',
        'modify_assets': lambda assets: remove_largest_asset(assets, 'electrolyzer'),
    },
    {
        'name': 'Demand Surge +20%',
        'description': 'Contractual minimum output increases by 20%',
        'modify_params': {'min_daily_output_kg': 6000},  # up from 5000
    },
]


def remove_largest_asset(assets: List[Dict], asset_type_keyword: str) -> List[Dict]:
    """Helper: Remove the largest asset matching the type keyword."""
    matching_assets = [a for a in assets if asset_type_keyword.lower() in a['asset_type'].lower()]

    if not matching_assets:
        return assets  # No matching assets, return unchanged

    # Find largest by max_capacity
    largest = max(matching_assets, key=lambda a: a['max_capacity'])

    # Return list without the largest
    return [a for a in assets if a['id'] != largest['id']]


def run_all_scenarios(
    baseline_prices: List[float],
    baseline_assets: List[Dict[str, Any]],
    baseline_result: Dict[str, Any],
    min_daily_output_kg: float = 5000.0,
    max_ramp_rate_mw: float = 5.0
) -> List[Dict[str, Any]]:
    """
    Run all predefined scenarios and compare to baseline.

    Args:
        baseline_prices: Original electricity prices
        baseline_assets: Original asset list
        baseline_result: Result from baseline optimization
        min_daily_output_kg: Default minimum daily output
        max_ramp_rate_mw: Default ramp rate constraint

    Returns:
        List of scenario result dicts with comparison to baseline
    """

    print(f"🔬 Running {len(SCENARIOS)} scenario analyses...")

    scenario_results = []

    for scenario_def in SCENARIOS:
        try:
            # Start with baseline inputs
            prices = deepcopy(baseline_prices)
            assets = deepcopy(baseline_assets)
            params = {
                'min_daily_output_kg': min_daily_output_kg,
                'max_ramp_rate_mw': max_ramp_rate_mw
            }

            # Apply scenario modifications
            if 'modify_prices' in scenario_def:
                prices = scenario_def['modify_prices'](prices)

            if 'modify_assets' in scenario_def:
                assets = scenario_def['modify_assets'](assets)

            if 'modify_params' in scenario_def:
                params.update(scenario_def['modify_params'])

            # Run optimization with modified inputs
            print(f"   🔬 Scenario: {scenario_def['name']}")

            result = optimize_production(
                electricity_prices=prices,
                assets=assets,
                min_daily_output_kg=params['min_daily_output_kg'],
                max_ramp_rate_mw=params['max_ramp_rate_mw']
            )

            # Compare to baseline
            cost_delta = result['objective_value'] - baseline_result['objective_value']
            cost_delta_pct = 100 * cost_delta / baseline_result['objective_value']

            savings_delta = baseline_result['savings_vs_baseline'] - result['savings_vs_baseline']

            # Determine recommendation
            recommendation = generate_recommendation(scenario_def['name'], result, baseline_result)

            # Build scenario result
            scenario_result = {
                'scenario_name': scenario_def['name'],
                'description': scenario_def['description'],
                'parameters': {
                    'price_multiplier': prices[0] / baseline_prices[0] if 'modify_prices' in scenario_def else 1.0,
                    'assets_online': len(assets),
                    'min_daily_output_kg': params['min_daily_output_kg']
                },
                'result_summary': {
                    'total_cost': result['objective_value'],
                    'savings_vs_baseline': result['savings_vs_baseline'],
                    'feasible': True
                },
                'compared_to_baseline': {
                    'cost_delta': round(cost_delta, 2),
                    'cost_delta_pct': round(cost_delta_pct, 1),
                    'savings_delta': round(savings_delta, 2),
                    'recommendation': recommendation
                }
            }

            scenario_results.append(scenario_result)

            print(f"      → Cost change: ${cost_delta:+.0f} ({cost_delta_pct:+.1f}%)")

        except Exception as e:
            # If scenario optimization fails (e.g., infeasible), log it
            print(f"   ⚠️  Scenario '{scenario_def['name']}' failed: {e}")

            scenario_result = {
                'scenario_name': scenario_def['name'],
                'description': scenario_def['description'],
                'parameters': {},
                'result_summary': {
                    'feasible': False,
                    'error': str(e)
                },
                'compared_to_baseline': {
                    'recommendation': 'Scenario is infeasible with current constraints'
                }
            }

            scenario_results.append(scenario_result)

    print(f"✅ Completed {len(scenario_results)} scenarios")
    return scenario_results


def generate_recommendation(
    scenario_name: str,
    scenario_result: Dict,
    baseline_result: Dict
) -> str:
    """Generate a human-readable recommendation based on scenario results."""

    cost_delta = scenario_result['objective_value'] - baseline_result['objective_value']

    if 'Price Spike' in scenario_name:
        if cost_delta > 0:
            return "Reduce production during peak hours. Consider storage or demand response programs."
        else:
            return "Optimization can still find savings even with higher prices."

    elif 'Price Drop' in scenario_name:
        if cost_delta < 0:
            return "Increase production to take advantage of low prices. Consider over-production for storage."
        else:
            return "Maintain current optimization strategy."

    elif 'Offline' in scenario_name or 'Electrolyzer' in scenario_name:
        if cost_delta > 1000:
            return "Significant cost increase. Prioritize equipment maintenance scheduling to avoid outages."
        else:
            return "Remaining assets can compensate with acceptable cost increase."

    elif 'Demand Surge' in scenario_name or 'Output' in scenario_name:
        if cost_delta > 2000:
            return "High demand significantly increases costs. Negotiate pricing or add capacity."
        else:
            return "Increased demand can be met within acceptable cost parameters."

    else:
        return "Review optimization schedule for operational adjustments."


def run_single_scenario(
    scenario_name: str,
    baseline_prices: List[float],
    baseline_assets: List[Dict[str, Any]],
    baseline_result: Dict[str, Any],
    **kwargs
) -> Dict[str, Any]:
    """
    Run a single custom scenario (for API/user-defined scenarios).

    kwargs can include:
    - price_multiplier: float
    - remove_asset_id: str
    - min_daily_output_kg: float
    - max_ramp_rate_mw: float
    """

    prices = deepcopy(baseline_prices)
    assets = deepcopy(baseline_assets)

    # Apply custom modifications
    if 'price_multiplier' in kwargs:
        prices = [p * kwargs['price_multiplier'] for p in prices]

    if 'remove_asset_id' in kwargs:
        assets = [a for a in assets if a['id'] != kwargs['remove_asset_id']]

    min_output = kwargs.get('min_daily_output_kg', 5000.0)
    max_ramp = kwargs.get('max_ramp_rate_mw', 5.0)

    # Run optimization
    result = optimize_production(
        electricity_prices=prices,
        assets=assets,
        min_daily_output_kg=min_output,
        max_ramp_rate_mw=max_ramp
    )

    # Build comparison
    cost_delta = result['objective_value'] - baseline_result['objective_value']

    return {
        'scenario_name': scenario_name,
        'parameters': kwargs,
        'result_summary': {
            'total_cost': result['objective_value'],
            'savings_vs_baseline': result['savings_vs_baseline']
        },
        'compared_to_baseline': {
            'cost_delta': round(cost_delta, 2),
            'recommendation': generate_recommendation(scenario_name, result, baseline_result)
        }
    }
