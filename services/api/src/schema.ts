/**
 * GraphQL Type Definitions
 */

export const typeDefs = `#graphql
  scalar JSON

  type Query {
    dashboardSummary(facilityId: ID!): DashboardSummary!
    latestOptimization(facilityId: ID!): OptimizationResult
    scenarios(facilityId: ID!): [Scenario!]!
    electricityPrices(region: String, hoursBack: Int): [ElectricityPrice!]!
  }

  type Mutation {
    explainScenario(facilityId: ID!, scenarioName: String!): ScenarioExplanation!
  }

  type ScenarioExplanation {
    scenarioName: String!
    explanation: String!
    data: Scenario!
  }

  type DashboardSummary {
    facilityName: String!
    currentOutputKgH: Float
    currentPowerConsumptionKw: Float
    currentElectricityPriceMwh: Float
    currentEfficiencyPct: Float
    optimizedSavings24h: Float
    scenarioCount: Int
    lastModelRun: String
  }

  type OptimizationResult {
    id: ID!
    createdAt: String!
    optimizationType: String!
    objectiveValue: Float
    savingsVsBaseline: Float
    schedule: JSON
    constraintsApplied: JSON
  }

  type Scenario {
    id: ID!
    scenarioName: String!
    parameters: JSON
    resultSummary: JSON
    comparedToBaseline: JSON
    createdAt: String
  }

  type ElectricityPrice {
    time: String!
    region: String!
    pricePerMwh: Float!
    priceType: String
  }
`;
