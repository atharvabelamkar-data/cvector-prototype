"""
LP Optimizer — Economic Production Scheduling

This is the core value proposition of CVector: minimize energy costs while meeting
production constraints.

Problem: Given forecasted electricity prices and plant constraints, what is the optimal
hourly production schedule for the next 24 hours?

Objective: Minimize total energy cost
Constraints:
- Asset capacity limits (min/max MW)
- Ramp rate limits (equipment can't change too fast)
- Minimum daily output (contractual obligations)
- Equipment efficiency (power → hydrogen conversion)

The $ savings vs. baseline is THE DEMO NUMBER.
"""

import pulp
from typing import List, Dict, Any


def optimize_production(
    electricity_prices: List[float],
    assets: List[Dict[str, Any]],
    min_daily_output_kg: float = 12000.0,
    max_ramp_rate_mw: float = 5.0,
) -> Dict[str, Any]:
    """
    Optimize hydrogen production schedule to minimize energy costs.

    Args:
        electricity_prices: List of 24 hourly prices ($/MWh)
        assets: List of asset dicts with keys: id, name, max_capacity, min_capacity, efficiency
        min_daily_output_kg: Minimum hydrogen output required per day (kg)
        max_ramp_rate_mw: Maximum MW change per hour (equipment constraint)

    Returns:
        dict with:
        - objective_value: Total optimized cost ($)
        - baseline_cost: Cost if running flat at average capacity ($)
        - savings_vs_baseline: $ saved compared to baseline
        - schedule: Hourly production schedule per asset
        - constraints_applied: Summary of constraints used
    """

    print(f"⚙️  Starting LP optimization for {len(assets)} assets over 24 hours")

    if len(electricity_prices) != 24:
        raise ValueError(f"Expected 24 hourly prices, got {len(electricity_prices)}")

    # ============================================
    # Decision Variables
    # ============================================
    # production[asset_id, hour] = MW output for that asset at that hour
    production = pulp.LpVariable.dicts(
        "production",
        ((asset['id'], t) for asset in assets for t in range(24)),
        lowBound=0,
        cat='Continuous'
    )

    # ============================================
    # Create Optimization Problem
    # ============================================
    problem = pulp.LpProblem("Hydrogen_Production_Cost_Minimization", pulp.LpMinimize)

    # ============================================
    # Objective Function: Minimize total energy cost
    # ============================================
    total_cost = 0

    for t in range(24):
        hour_cost = 0
        for asset in assets:
            # Power consumed (MW) = production (MW) / efficiency
            # Efficiency is like 0.72, meaning 72% efficient
            # PuLP requires multiplication instead of division
            power_consumed_mw = production[(asset['id'], t)] * (1.0 / asset['efficiency'])

            # Cost = power (MW) * price ($/MWh) * 1 hour = $
            hour_cost += power_consumed_mw * electricity_prices[t]

        total_cost += hour_cost

    problem += total_cost, "Total_Energy_Cost"

    # ============================================
    # Constraints
    # ============================================

    # Constraint 1: Capacity bounds (each asset has min/max limits)
    for t in range(24):
        for asset in assets:
            problem += (
                production[(asset['id'], t)] >= asset['min_capacity'],
                f"Min_Capacity_{asset['id']}_{t}"
            )
            problem += (
                production[(asset['id'], t)] <= asset['max_capacity'],
                f"Max_Capacity_{asset['id']}_{t}"
            )

    # Constraint 2: Ramp rate limits (can't change production too fast)
    for t in range(1, 24):  # Start from hour 1
        for asset in assets:
            # Increase constraint
            problem += (
                production[(asset['id'], t)] - production[(asset['id'], t-1)] <= max_ramp_rate_mw,
                f"Ramp_Up_{asset['id']}_{t}"
            )
            # Decrease constraint
            problem += (
                production[(asset['id'], t-1)] - production[(asset['id'], t)] <= max_ramp_rate_mw,
                f"Ramp_Down_{asset['id']}_{t}"
            )

    # Constraint 3: Minimum daily hydrogen output
    # Conversion: 55 kWh/kg hydrogen (typical electrolysis)
    # production (MW) * efficiency = effective MW
    # effective MW * 1000 kW/MW * 1 hour / 55 kWh/kg = kg hydrogen
    total_daily_production_kg = 0

    for t in range(24):
        for asset in assets:
            # production[MW] * efficiency * 1000 [kW/MW] * 1 [hour] / 55 [kWh/kg] = kg
            kg_this_hour = (
                production[(asset['id'], t)] *
                asset['efficiency'] *
                1000.0 /
                55.0
            )
            total_daily_production_kg += kg_this_hour

    problem += (
        total_daily_production_kg >= min_daily_output_kg,
        "Minimum_Daily_Output"
    )

    # ============================================
    # Solve
    # ============================================
    print(f"   📐 Setting up {len(problem.variables())} variables, {len(problem.constraints)} constraints")

    # Use CBC solver (open-source, included with PuLP)
    solver = pulp.PULP_CBC_CMD(msg=0)  # msg=0 suppresses solver output
    status = problem.solve(solver)

    if status != pulp.LpStatusOptimal:
        raise Exception(f"❌ Optimization failed with status: {pulp.LpStatus[status]}")

    # ============================================
    # Extract Results
    # ============================================
    optimized_cost = pulp.value(problem.objective)

    print(f"   ✅ Optimization solved: ${optimized_cost:.2f} total cost")

    # ============================================
    # Calculate Baseline Cost (for comparison)
    # ============================================
    # Baseline = running all assets at average capacity (flat schedule)
    baseline_schedule = []
    total_baseline_cost = 0

    for t in range(24):
        for asset in assets:
            # Average capacity
            avg_capacity_mw = (asset['max_capacity'] + asset['min_capacity']) / 2.0

            # Power consumed at average capacity
            power_mw = avg_capacity_mw / asset['efficiency']

            # Cost for this hour
            cost = power_mw * electricity_prices[t]
            total_baseline_cost += cost

    baseline_cost = total_baseline_cost

    # ============================================
    # Savings Calculation ⭐
    # ============================================
    savings_vs_baseline = baseline_cost - optimized_cost

    print(f"   💰 Baseline cost (flat schedule): ${baseline_cost:.2f}")
    print(f"   💰 Optimized cost: ${optimized_cost:.2f}")
    print(f"   ⭐ SAVINGS: ${savings_vs_baseline:.2f} ({100 * savings_vs_baseline / baseline_cost:.1f}%)")

    # ============================================
    # Build Schedule Output
    # ============================================
    schedule = []

    for t in range(24):
        for asset in assets:
            production_mw = pulp.value(production[(asset['id'], t)])
            power_consumed_mw = production_mw / asset['efficiency']
            hour_cost = power_consumed_mw * electricity_prices[t]

            schedule.append({
                'hour': t,
                'asset_id': str(asset['id']),
                'asset_name': asset['name'],
                'production_mw': round(production_mw, 2),
                'power_consumption_mw': round(power_consumed_mw, 2),
                'electricity_price_mwh': round(electricity_prices[t], 2),
                'cost_usd': round(hour_cost, 2)
            })

    # ============================================
    # Return Complete Results
    # ============================================
    return {
        'objective_value': round(optimized_cost, 2),
        'baseline_cost': round(baseline_cost, 2),
        'savings_vs_baseline': round(savings_vs_baseline, 2),
        'savings_percentage': round(100 * savings_vs_baseline / baseline_cost, 1),
        'schedule': schedule,
        'constraints_applied': {
            'min_daily_output_kg': min_daily_output_kg,
            'max_ramp_rate_mw': max_ramp_rate_mw,
            'assets_online': len(assets),
            'optimization_horizon_hours': 24
        },
        'solver_status': pulp.LpStatus[status]
    }


def validate_optimizer_inputs(
    electricity_prices: List[float],
    assets: List[Dict[str, Any]]
) -> None:
    """Validate inputs before running optimization."""

    if not electricity_prices or len(electricity_prices) != 24:
        raise ValueError(f"Expected 24 hourly prices, got {len(electricity_prices)}")

    if not assets:
        raise ValueError("No assets provided")

    for asset in assets:
        required_keys = ['id', 'name', 'max_capacity', 'min_capacity', 'efficiency']
        for key in required_keys:
            if key not in asset:
                raise ValueError(f"Asset missing required key: {key}")

        if asset['min_capacity'] > asset['max_capacity']:
            raise ValueError(f"Asset {asset['name']}: min_capacity > max_capacity")

        if asset['efficiency'] <= 0 or asset['efficiency'] > 1:
            raise ValueError(f"Asset {asset['name']}: efficiency must be between 0 and 1")
