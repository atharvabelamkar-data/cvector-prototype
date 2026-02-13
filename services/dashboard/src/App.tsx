import { useState } from 'react';
import { ApolloProvider, gql, useQuery, useMutation } from '@apollo/client';
import { BarChart, ComposedChart, Area, Bar, Line, XAxis, YAxis, Tooltip, ResponsiveContainer, ReferenceLine, Cell } from 'recharts';
import { client } from './lib/apollo-client';
import './App.css';

const FACILITY_ID = 'a1b2c3d4-e5f6-7890-abcd-ef1234567890';

// ─── GraphQL Queries ───

const DASHBOARD_SUMMARY = gql`
  query DashboardSummary($facilityId: ID!) {
    dashboardSummary(facilityId: $facilityId) {
      facilityName
      currentOutputKgH
      currentPowerConsumptionKw
      currentElectricityPriceMwh
      optimizedSavings24h
      scenarioCount
      lastModelRun
    }
  }
`;

const ELECTRICITY_PRICES = gql`
  query ElectricityPrices($region: String, $hoursBack: Int) {
    electricityPrices(region: $region, hoursBack: $hoursBack) {
      time
      pricePerMwh
    }
  }
`;

const LATEST_OPTIMIZATION = gql`
  query LatestOptimization($facilityId: ID!) {
    latestOptimization(facilityId: $facilityId) {
      objectiveValue
      savingsVsBaseline
      schedule
      constraintsApplied
      createdAt
    }
  }
`;

const ALL_SCENARIOS = gql`
  query Scenarios($facilityId: ID!) {
    scenarios(facilityId: $facilityId) {
      scenarioName
      parameters
      resultSummary
      comparedToBaseline
    }
  }
`;

const EXPLAIN_SCENARIO = gql`
  mutation ExplainScenario($facilityId: ID!, $scenarioName: String!) {
    explainScenario(facilityId: $facilityId, scenarioName: $scenarioName) {
      scenarioName
      explanation
    }
  }
`;

// ─── Helpers ───

function priceLevel(price: number | null): { label: string; color: string; bg: string } {
  if (price === null) return { label: 'Unknown', color: 'var(--text-secondary)', bg: 'var(--bg-card)' };
  if (price < 30) return { label: 'Low — good time to produce', color: 'var(--success)', bg: 'rgba(16,185,129,0.08)' };
  if (price < 50) return { label: 'Moderate', color: 'var(--warning)', bg: 'rgba(245,158,11,0.08)' };
  return { label: 'High — consider reducing output', color: 'var(--error)', bg: 'rgba(239,68,68,0.08)' };
}

function formatTime(iso: string | null): string {
  if (!iso) return '—';
  const d = new Date(iso);
  const now = new Date();
  const diffSec = Math.round((now.getTime() - d.getTime()) / 1000);
  if (diffSec < 60) return `${diffSec}s ago`;
  if (diffSec < 3600) return `${Math.round(diffSec / 60)}m ago`;
  return `${Math.round(diffSec / 3600)}h ago`;
}

function formatHour(iso: string): string {
  const d = new Date(iso);
  return d.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', hour12: true });
}

function priceBarColor(price: number): string {
  if (price < 30) return '#10b981';
  if (price < 50) return '#f59e0b';
  return '#ef4444';
}

// ─── Scenario metadata ───

const SCENARIO_META: Record<string, { icon: string; question: string }> = {
  'Price Spike +30%': { icon: '\u26A1', question: 'What if electricity prices surge 30%?' },
  'Price Drop -20%': { icon: '\uD83D\uDCC9', question: 'What if electricity prices drop 20%?' },
  'Electrolyzer Offline': { icon: '\uD83D\uDD27', question: 'What if our largest electrolyzer goes down?' },
  'Demand Surge +20%': { icon: '\uD83D\uDCC8', question: 'What if customer demand increases 20%?' },
};

// ─── Dashboard Component ───

function Dashboard() {
  const [selectedScenario, setSelectedScenario] = useState<string | null>(null);
  const [explanation, setExplanation] = useState<string | null>(null);

  // Queries
  const { data: summaryData } = useQuery(DASHBOARD_SUMMARY, {
    variables: { facilityId: FACILITY_ID },
    pollInterval: 10000,
  });

  const { data: priceData } = useQuery(ELECTRICITY_PRICES, {
    variables: { region: 'ERCOT', hoursBack: 24 },
    pollInterval: 30000,
  });

  const { data: optData } = useQuery(LATEST_OPTIMIZATION, {
    variables: { facilityId: FACILITY_ID },
    pollInterval: 30000,
  });

  const { data: scenarioData } = useQuery(ALL_SCENARIOS, {
    variables: { facilityId: FACILITY_ID },
    pollInterval: 60000,
  });

  const [explainScenario, { loading: explaining, error: explainError }] = useMutation(EXPLAIN_SCENARIO, {
    onCompleted: (result) => setExplanation(result.explainScenario.explanation),
  });

  const summary = summaryData?.dashboardSummary;
  const prices = priceData?.electricityPrices || [];
  const optimization = optData?.latestOptimization;

  // Derive computed values
  const currentPrice = summary?.currentElectricityPriceMwh;
  const currentOutput = summary?.currentOutputKgH;
  const currentPower = summary?.currentPowerConsumptionKw;
  const level = priceLevel(currentPrice);

  // Cost per kg = power_MW * price_$/MWh / output_kg/h
  const costPerKg = (currentPower && currentPrice && currentOutput && currentOutput > 0)
    ? (currentPower * currentPrice / currentOutput)
    : null;

  // Price chart data (reverse to chronological)
  const priceChartData = [...prices]
    .reverse()
    .map((p: any) => ({
      time: formatHour(p.time),
      price: p.pricePerMwh,
    }));

  // Optimization recommendations
  const schedule = optimization?.schedule || [];
  const savings = optimization?.savingsVsBaseline;
  const baselineCost = savings && optimization?.objectiveValue
    ? optimization.objectiveValue + savings
    : null;

  // Build schedule chart: aggregate production per hour, merge with prices
  const scheduleChartData = (() => {
    if (!schedule.length) return [];

    // Aggregate total production MW per hour across all assets
    const byHour = new Map<number, number>();
    schedule.forEach((entry: any) => {
      byHour.set(entry.hour, (byHour.get(entry.hour) || 0) + entry.production_mw);
    });

    // Price data (chronological)
    const sortedPrices = [...prices].reverse();

    // Baseline = constant average across all hours
    const totalProd = Array.from(byHour.values()).reduce((s, v) => s + v, 0);
    const baselineMw = byHour.size > 0 ? totalProd / byHour.size : 0;

    return Array.from({ length: Math.min(24, byHour.size) }, (_, h) => ({
      hour: `${h.toString().padStart(2, '0')}:00`,
      production: +(byHour.get(h) || 0).toFixed(1),
      baseline: +baselineMw.toFixed(1),
      price: +(sortedPrices[h]?.pricePerMwh || 0).toFixed(1),
    }));
  })();

  // Build shift-by-shift schedule blocks (4 × 6h shifts)
  const scheduleBlocks = (() => {
    if (scheduleChartData.length < 24) return [];
    const shifts = [
      { label: '00:00 – 06:00', name: 'Overnight', hours: scheduleChartData.slice(0, 6) },
      { label: '06:00 – 12:00', name: 'Morning', hours: scheduleChartData.slice(6, 12) },
      { label: '12:00 – 18:00', name: 'Afternoon', hours: scheduleChartData.slice(12, 18) },
      { label: '18:00 – 00:00', name: 'Evening', hours: scheduleChartData.slice(18, 24) },
    ];
    return shifts.map(s => {
      const avgProd = s.hours.reduce((sum, h) => sum + h.production, 0) / s.hours.length;
      const avgPrice = s.hours.reduce((sum, h) => sum + h.price, 0) / s.hours.length;
      const action = avgPrice < 35
        ? 'Run at full capacity'
        : avgPrice > 50
          ? 'Reduce to minimum'
          : 'Normal operation';
      const level = avgPrice < 35 ? 'cheap' : avgPrice > 50 ? 'expensive' : 'moderate';
      return { ...s, avgProd, avgPrice, action, level };
    });
  })();

  // Generate simple recommendations from schedule
  const recommendations = generateRecommendations(schedule, prices);

  // Get unique scenarios (latest per name)
  const scenarioMap = new Map<string, any>();
  (scenarioData?.scenarios || []).forEach((s: any) => {
    if (!scenarioMap.has(s.scenarioName)) {
      scenarioMap.set(s.scenarioName, s);
    }
  });

  const handleScenarioClick = (name: string) => {
    setSelectedScenario(name);
    setExplanation(null);
    explainScenario({ variables: { facilityId: FACILITY_ID, scenarioName: name } });
  };

  return (
    <div className="dashboard">
      {/* ─── Header ─── */}
      <header>
        <div className="header-top">
          <h1>CVector</h1>
          <span className="badge">PROTOTYPE</span>
        </div>
        <p className="subtitle">{summary?.facilityName || 'Green Hydrogen Plant — Gulf Coast'}</p>
        <p className="last-run">
          {summary?.lastModelRun
            ? `Optimizer last ran ${formatTime(summary.lastModelRun)} \u00b7 Updates every 60s`
            : 'Waiting for optimizer...'}
        </p>
      </header>

      {/* ═══════════════════════════════════════════
          SECTION 1: MARKET DATA
          ═══════════════════════════════════════════ */}
      <section className="panel">
        <h2>Market Data — ERCOT Electricity</h2>
        <p className="panel-desc">Real-time electricity prices from the Texas grid. Production cost is directly tied to these prices.</p>

        <div className="market-row">
          <div className="market-price-box" style={{ borderColor: level.color, background: level.bg }}>
            <span className="label">Current Price</span>
            <span className="big-number" style={{ color: level.color }}>
              ${currentPrice?.toFixed(1) ?? '—'}
            </span>
            <span className="unit">$/MWh</span>
            <span className="price-status" style={{ color: level.color }}>{level.label}</span>
          </div>

          <div className="price-chart-container">
            <span className="chart-title">Last 24 Hours — Electricity Price ($/MWh)</span>
            <ResponsiveContainer width="100%" height={180}>
              <BarChart data={priceChartData} margin={{ top: 5, right: 10, left: 0, bottom: 0 }}>
                <XAxis
                  dataKey="time"
                  tick={{ fill: '#8892a8', fontSize: 10 }}
                  interval={Math.floor(priceChartData.length / 6)}
                  axisLine={{ stroke: '#2a3250' }}
                  tickLine={false}
                />
                <YAxis
                  tick={{ fill: '#8892a8', fontSize: 10 }}
                  axisLine={false}
                  tickLine={false}
                  width={35}
                />
                <Tooltip
                  contentStyle={{ background: '#1a2030', border: '1px solid #2a3250', borderRadius: 8, color: '#e4e7eb' }}
                  formatter={(value: number) => [`$${value.toFixed(1)}/MWh`, 'Price']}
                />
                <ReferenceLine y={30} stroke="#10b981" strokeDasharray="3 3" label={{ value: 'Low', fill: '#10b981', fontSize: 10 }} />
                <ReferenceLine y={50} stroke="#ef4444" strokeDasharray="3 3" label={{ value: 'High', fill: '#ef4444', fontSize: 10 }} />
                <Bar dataKey="price" radius={[2, 2, 0, 0]}>
                  {priceChartData.map((entry: any, i: number) => (
                    <Cell key={i} fill={priceBarColor(entry.price)} />
                  ))}
                </Bar>
              </BarChart>
            </ResponsiveContainer>
          </div>
        </div>
      </section>

      {/* ═══════════════════════════════════════════
          SECTION 2: PLANT OPERATIONS
          ═══════════════════════════════════════════ */}
      <section className="panel">
        <h2>Plant Operations</h2>
        <p className="panel-desc">Live readings from plant sensors, updated every 10 seconds.</p>

        <div className="ops-grid">
          <div className="ops-card">
            <span className="label">Hydrogen Output</span>
            <span className="ops-value">{currentOutput?.toFixed(1) ?? '—'}</span>
            <span className="unit">kg/hour</span>
          </div>
          <div className="ops-card">
            <span className="label">Power Consumption</span>
            <span className="ops-value">{currentPower?.toFixed(1) ?? '—'}</span>
            <span className="unit">MW</span>
          </div>
          <div className="ops-card highlight-cost">
            <span className="label">Current Production Cost</span>
            <span className="ops-value" style={{ color: level.color }}>
              ${costPerKg?.toFixed(2) ?? '—'}
            </span>
            <span className="unit">per kg of H{'\u2082'}</span>
            <span className="cost-breakdown">
              {currentPower && currentPrice
                ? `(${currentPower.toFixed(1)} MW \u00d7 $${currentPrice.toFixed(1)}/MWh \u00f7 ${currentOutput?.toFixed(1)} kg/h)`
                : ''}
            </span>
          </div>
        </div>
      </section>

      {/* ═══════════════════════════════════════════
          SECTION 3: OPTIMIZATION RECOMMENDATIONS
          ═══════════════════════════════════════════ */}
      <section className="panel">
        <h2>Optimization Engine</h2>
        <p className="panel-desc">
          Our LP optimizer analyzes 24 hours of forecasted electricity prices and finds the cheapest production schedule
          while meeting your contractual output minimums.
        </p>

        {savings != null ? (
          <>
            <div className="savings-hero">
              <div className="savings-box">
                <span className="label">Projected 24h Savings</span>
                <span className="savings-number">${savings.toFixed(0)}</span>
                <span className="savings-context">
                  saved by shifting production to off-peak hours
                </span>
              </div>
              <div className="savings-comparison">
                <div className="comparison-item">
                  <span className="label">Without optimization</span>
                  <span className="comparison-value">${baselineCost?.toFixed(0) ?? '—'}</span>
                  <span className="comparison-desc">Running at constant output all day</span>
                </div>
                <div className="comparison-arrow">{'\u2192'}</div>
                <div className="comparison-item">
                  <span className="label">With optimization</span>
                  <span className="comparison-value optimized">${optimization?.objectiveValue?.toFixed(0) ?? '—'}</span>
                  <span className="comparison-desc">Following optimized schedule</span>
                </div>
              </div>
            </div>

            {scheduleChartData.length > 0 && (
              <div className="schedule-chart">
                <h3>Recommended 24h Production Schedule</h3>
                <p className="schedule-chart-desc">
                  Green area = recommended output (MW). Orange line = electricity price.
                  The optimizer ramps production up when prices are low and down when prices spike.
                </p>
                <ResponsiveContainer width="100%" height={220}>
                  <ComposedChart data={scheduleChartData} margin={{ top: 10, right: 50, left: 10, bottom: 0 }}>
                    <XAxis
                      dataKey="hour"
                      tick={{ fill: '#8892a8', fontSize: 10 }}
                      interval={3}
                      axisLine={{ stroke: '#2a3250' }}
                      tickLine={false}
                    />
                    <YAxis
                      yAxisId="left"
                      tick={{ fill: '#8892a8', fontSize: 10 }}
                      axisLine={false}
                      tickLine={false}
                      width={40}
                      label={{ value: 'MW', fill: '#8892a8', fontSize: 10, position: 'insideTopLeft', offset: -5 }}
                    />
                    <YAxis
                      yAxisId="right"
                      orientation="right"
                      tick={{ fill: '#f59e0b', fontSize: 10 }}
                      axisLine={false}
                      tickLine={false}
                      width={50}
                      label={{ value: '$/MWh', fill: '#f59e0b', fontSize: 10, position: 'insideTopRight', offset: -5 }}
                    />
                    <Tooltip
                      contentStyle={{ background: '#1a2030', border: '1px solid #2a3250', borderRadius: 8, color: '#e4e7eb' }}
                      formatter={(value: number, name: string) => {
                        if (name === 'production') return [`${value.toFixed(1)} MW`, 'Recommended Output'];
                        if (name === 'price') return [`$${value.toFixed(1)}/MWh`, 'Electricity Price'];
                        return [value, name];
                      }}
                    />
                    <Area
                      yAxisId="left"
                      type="monotone"
                      dataKey="production"
                      fill="#10b981"
                      fillOpacity={0.2}
                      stroke="#10b981"
                      strokeWidth={2}
                    />
                    <Line
                      yAxisId="right"
                      type="monotone"
                      dataKey="price"
                      stroke="#f59e0b"
                      strokeWidth={2}
                      dot={false}
                      strokeDasharray="4 2"
                    />
                  </ComposedChart>
                </ResponsiveContainer>
              </div>
            )}

            {scheduleBlocks.length > 0 && (
              <div className="shift-schedule">
                <h3>Shift-by-Shift Operating Plan</h3>
                <div className="shift-grid">
                  {scheduleBlocks.map((shift, i) => (
                    <div key={i} className={`shift-card ${shift.level}`}>
                      <span className="shift-time">{shift.label}</span>
                      <span className="shift-name">{shift.name}</span>
                      <span className="shift-production">{shift.avgProd.toFixed(1)} MW</span>
                      <span className="shift-price">${shift.avgPrice.toFixed(0)}/MWh avg</span>
                      <span className="shift-action">{shift.action}</span>
                    </div>
                  ))}
                </div>
              </div>
            )}

            {recommendations.length > 0 && (
              <div className="recommendations">
                <h3>Recommendations</h3>
                {recommendations.map((rec, i) => (
                  <div key={i} className={`rec-item ${rec.type}`}>
                    <span className="rec-icon">{rec.icon}</span>
                    <span className="rec-text">{rec.text}</span>
                  </div>
                ))}
              </div>
            )}
          </>
        ) : (
          <div className="waiting-box">
            Waiting for optimizer to run... (runs every 60 seconds)
          </div>
        )}
      </section>

      {/* ═══════════════════════════════════════════
          SECTION 4: SCENARIO ANALYSIS
          ═══════════════════════════════════════════ */}
      <section className="panel">
        <h2>What-If Scenarios</h2>
        <p className="panel-desc">
          Explore how changes in market conditions or plant status would affect your costs.
          Click any scenario for a detailed AI-generated explanation.
        </p>

        <div className="scenario-grid">
          {Object.entries(SCENARIO_META).map(([name, meta]) => {
            const s = scenarioMap.get(name);
            const costDelta = s?.comparedToBaseline?.cost_delta;
            const feasible = s?.resultSummary?.feasible;
            const isSelected = selectedScenario === name;

            return (
              <button
                key={name}
                className={`scenario-card ${isSelected ? 'active' : ''}`}
                onClick={() => handleScenarioClick(name)}
                disabled={explaining}
              >
                <span className="scenario-icon">{meta.icon}</span>
                <h3>{name}</h3>
                <p className="scenario-question">{meta.question}</p>
                {s && (
                  <div className="scenario-result">
                    <span className={`scenario-delta ${costDelta > 0 ? 'negative' : 'positive'}`}>
                      {costDelta > 0 ? '+' : ''}${costDelta?.toFixed(0)} cost impact
                    </span>
                    <span className={`scenario-feasibility ${feasible ? 'feasible' : 'infeasible'}`}>
                      {feasible ? 'Feasible' : 'Infeasible'}
                    </span>
                  </div>
                )}
              </button>
            );
          })}
        </div>

        {/* AI Explanation */}
        {explaining && (
          <div className="explanation-panel loading">
            <div className="spinner" />
            <p>Analyzing scenario with AI...</p>
          </div>
        )}

        {explainError && !explaining && (
          <div className="explanation-panel error">
            <h3>Error</h3>
            <p>{explainError.message}</p>
          </div>
        )}

        {explanation && !explaining && (
          <div className="explanation-panel">
            <h3>{selectedScenario} — AI Analysis</h3>
            <div className="explanation-text">
              {explanation.split('\n\n').map((p: string, i: number) => (
                <p key={i}>{p}</p>
              ))}
            </div>
          </div>
        )}
      </section>

      {/* Footer */}
      <footer>
        <p>CVector Prototype — Green Hydrogen Production Optimizer</p>
        <p className="tech-stack">
          MQTT + TimescaleDB + PuLP Optimizer + GraphQL + React + OpenAI
        </p>
      </footer>
    </div>
  );
}

// ─── Generate operator-friendly recommendations from schedule + prices ───

function generateRecommendations(
  schedule: any[],
  prices: any[]
): { icon: string; text: string; type: string }[] {
  if (!schedule.length || !prices.length) return [];

  const recs: { icon: string; text: string; type: string }[] = [];

  // Find cheapest and most expensive hours from price data
  const sortedPrices = [...prices].sort((a: any, b: any) => a.pricePerMwh - b.pricePerMwh);
  const cheapest = sortedPrices[0];
  const expensive = sortedPrices[sortedPrices.length - 1];

  if (cheapest) {
    const time = formatHour(cheapest.time);
    recs.push({
      icon: '\u2705',
      text: `Cheapest electricity was at ${time} ($${cheapest.pricePerMwh.toFixed(1)}/MWh) — maximize production during low-price windows like this.`,
      type: 'positive',
    });
  }

  if (expensive) {
    const time = formatHour(expensive.time);
    recs.push({
      icon: '\u26A0\uFE0F',
      text: `Most expensive electricity was at ${time} ($${expensive.pricePerMwh.toFixed(1)}/MWh) — reduce to minimum output during peak-price hours.`,
      type: 'warning',
    });
  }

  // Current price advice
  const currentPrice = prices[0]?.pricePerMwh;
  if (currentPrice && currentPrice < 30) {
    recs.push({
      icon: '\uD83D\uDE80',
      text: `Electricity is cheap right now ($${currentPrice.toFixed(1)}/MWh). This is a good time to run electrolyzers at full capacity.`,
      type: 'positive',
    });
  } else if (currentPrice && currentPrice > 50) {
    recs.push({
      icon: '\uD83D\uDED1',
      text: `Electricity is expensive right now ($${currentPrice.toFixed(1)}/MWh). Consider ramping down to minimum capacity until prices drop.`,
      type: 'warning',
    });
  }

  return recs;
}

// ─── App Wrapper ───

export default function App() {
  return (
    <ApolloProvider client={client}>
      <Dashboard />
    </ApolloProvider>
  );
}
