/**
 * CVector GraphQL API Server
 *
 * Apollo Server 4 with PostgreSQL backend
 */

import { ApolloServer } from '@apollo/server';
import { startStandaloneServer } from '@apollo/server/standalone';
import { GraphQLScalarType } from 'graphql';
import db from './db';
import { typeDefs } from './schema';
import { dashboardSummary } from './resolvers/dashboard';
import { latestOptimization } from './resolvers/optimization';
import { scenarios, electricityPrices } from './resolvers/scenarios';
import { explainScenarioMutation } from './resolvers/mutations';

// JSON scalar for handling JSON fields from database
const JSONScalar = new GraphQLScalarType({
  name: 'JSON',
  description: 'JSON scalar type',
  serialize: (value) => value,
  parseValue: (value) => value,
  parseLiteral: (ast: any) => ast.value,
});

// Resolvers
const resolvers = {
  JSON: JSONScalar,
  Query: {
    dashboardSummary,
    latestOptimization,
    scenarios,
    electricityPrices,
  },
  Mutation: {
    explainScenario: explainScenarioMutation,
  },
};

// Create Apollo Server
const server = new ApolloServer({
  typeDefs,
  resolvers,
});

// Start server
async function startServer() {
  const PORT = parseInt(process.env.PORT || '4000');

  const { url } = await startStandaloneServer(server, {
    listen: { port: PORT },
    context: async () => ({
      db,
    }),
  });

  console.log('================================================================================');
  console.log('🚀 CVector GraphQL API Server');
  console.log('================================================================================');
  console.log(`🌐 Server ready at: ${url}`);
  console.log(`📊 GraphQL Playground: ${url}`);
  console.log('================================================================================\n');
  console.log('Available queries:');
  console.log('  • dashboardSummary(facilityId: ID!)');
  console.log('  • latestOptimization(facilityId: ID!)');
  console.log('  • scenarios(facilityId: ID!)');
  console.log('  • electricityPrices(region: String, hoursBack: Int)');
  console.log('\nAvailable mutations:');
  console.log('  • explainScenario(facilityId: ID!, scenarioName: String!)');
  console.log('\nFacility ID: a1b2c3d4-e5f6-7890-abcd-ef1234567890');
  console.log('================================================================================\n');
}

startServer().catch((error) => {
  console.error('❌ Failed to start server:', error);
  process.exit(1);
});
