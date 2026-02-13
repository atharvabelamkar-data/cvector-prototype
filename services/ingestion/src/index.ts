import * as dotenv from 'dotenv';
import { MqttSubscriber } from './mqtt-subscriber';
import { DatabaseWriter } from './db-writer';
import { SensorMessage } from './schema-validator';

// Load environment variables
dotenv.config();

/**
 * Ingestion Service - Main Entry Point
 *
 * Architecture:
 * 1. Connect to MQTT broker and subscribe to sensor topics
 * 2. Validate incoming messages (Zod schema validation)
 * 3. Buffer messages for 1 second (batch processing)
 * 4. Bulk insert to TimescaleDB with idempotency
 * 5. Log stats every 30 seconds for observability
 *
 * This demonstrates:
 * - Industrial IoT data ingestion patterns
 * - Type-safe message validation
 * - Performance optimization (batching)
 * - Production-grade error handling
 */

const MQTT_BROKER = process.env.MQTT_BROKER || 'localhost';
const MQTT_PORT = parseInt(process.env.MQTT_PORT || '1883');
const DATABASE_URL = process.env.DATABASE_URL || 'postgresql://cvector:cvector_dev@localhost:5432/cvector';
const BATCH_INTERVAL_MS = 1000; // Flush buffer every 1 second
const STATS_INTERVAL_MS = 30000; // Log stats every 30 seconds

class IngestionService {
  private dbWriter: DatabaseWriter;
  private mqttSubscriber: MqttSubscriber;
  private flushInterval?: NodeJS.Timeout;
  private statsInterval?: NodeJS.Timeout;

  // Cumulative stats
  private totalInserted = 0;
  private totalFailed = 0;

  constructor() {
    this.dbWriter = new DatabaseWriter(DATABASE_URL);

    // Create MQTT subscriber with callback for batch processing
    this.mqttSubscriber = new MqttSubscriber(
      MQTT_BROKER,
      MQTT_PORT,
      this.handleBatch.bind(this)
    );
  }

  /**
   * Handle a batch of validated sensor messages
   * Insert to database and track stats
   */
  private async handleBatch(messages: SensorMessage[]): Promise<void> {
    try {
      const inserted = await this.dbWriter.insertBatch(messages);
      this.totalInserted += inserted;

      // Track failures (duplicates or constraint violations)
      const failed = messages.length - inserted;
      if (failed > 0) {
        this.totalFailed += failed;
      }
    } catch (error) {
      console.error('❌ Batch insert failed:', error);
      this.totalFailed += messages.length;
    }
  }

  /**
   * Log current stats (for observability)
   */
  private logStats(): void {
    const mqttStats = this.mqttSubscriber.getStats();

    console.log('\n' + '='.repeat(60));
    console.log('📊 INGESTION SERVICE STATS');
    console.log('='.repeat(60));
    console.log(`MQTT Messages:`);
    console.log(`  Received:  ${mqttStats.received.toLocaleString()}`);
    console.log(`  Validated: ${mqttStats.validated.toLocaleString()} (${((mqttStats.validated / Math.max(mqttStats.received, 1)) * 100).toFixed(1)}%)`);
    console.log(`  Rejected:  ${mqttStats.rejected.toLocaleString()}`);
    console.log(`  Buffered:  ${mqttStats.buffered.toLocaleString()}`);
    console.log(`\nDatabase Inserts:`);
    console.log(`  Inserted:  ${this.totalInserted.toLocaleString()}`);
    console.log(`  Failed:    ${this.totalFailed.toLocaleString()}`);
    console.log('='.repeat(60) + '\n');

    // Reset counters for next interval
    this.mqttSubscriber.resetStats();
  }

  /**
   * Start the ingestion service
   */
  async start(): Promise<void> {
    console.log('\n' + '='.repeat(60));
    console.log('🚀 CVECTOR INGESTION SERVICE');
    console.log('='.repeat(60));
    console.log(`MQTT Broker: ${MQTT_BROKER}:${MQTT_PORT}`);
    console.log(`Database: ${DATABASE_URL.replace(/:[^:@]+@/, ':****@')}`);  // Hide password
    console.log(`Batch Interval: ${BATCH_INTERVAL_MS}ms`);
    console.log(`Stats Interval: ${STATS_INTERVAL_MS}ms`);
    console.log('='.repeat(60) + '\n');

    try {
      // Test database connection
      console.log('🔍 Testing database connection...');
      const dbOk = await this.dbWriter.testConnection();
      if (!dbOk) {
        throw new Error('Database connection test failed');
      }

      // Connect to MQTT
      console.log('🔍 Connecting to MQTT broker...');
      await this.mqttSubscriber.connect();

      // Start periodic buffer flush (batch processing)
      this.flushInterval = setInterval(async () => {
        const flushed = await this.mqttSubscriber.flushBuffer();
        if (flushed > 0) {
          console.log(`✓ Flushed ${flushed} messages to database`);
        }
      }, BATCH_INTERVAL_MS);

      // Start periodic stats logging
      this.statsInterval = setInterval(() => {
        this.logStats();
      }, STATS_INTERVAL_MS);

      console.log('\n✅ Ingestion service started successfully\n');
      console.log('📡 Listening for sensor data on cvector/#...\n');
    } catch (error) {
      console.error('\n❌ Failed to start ingestion service:', error);
      await this.stop();
      process.exit(1);
    }
  }

  /**
   * Stop the ingestion service gracefully
   */
  async stop(): Promise<void> {
    console.log('\n🛑 Stopping ingestion service...');

    // Clear intervals
    if (this.flushInterval) {
      clearInterval(this.flushInterval);
    }
    if (this.statsInterval) {
      clearInterval(this.statsInterval);
    }

    // Disconnect MQTT (will flush remaining messages)
    await this.mqttSubscriber.disconnect();

    // Close database pool
    await this.dbWriter.close();

    console.log('✓ Ingestion service stopped\n');
  }
}

// Main execution
const service = new IngestionService();

// Handle graceful shutdown
process.on('SIGINT', async () => {
  await service.stop();
  process.exit(0);
});

process.on('SIGTERM', async () => {
  await service.stop();
  process.exit(0);
});

// Start the service
service.start().catch((error) => {
  console.error('Fatal error:', error);
  process.exit(1);
});
