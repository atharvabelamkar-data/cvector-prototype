import * as mqtt from 'mqtt';
import { validateSensorMessage, SensorMessage } from './schema-validator';

/**
 * MQTT Subscriber - Listens to sensor data messages
 *
 * Key design:
 * - Subscribes to wildcard topic (cvector/#) to catch all sensors
 * - Validates each message before queuing for database insert
 * - Buffers messages for batch processing (performance optimization)
 */

export class MqttSubscriber {
  private client: mqtt.MqttClient | null = null;
  private messageBuffer: SensorMessage[] = [];
  private onBatchReady: (messages: SensorMessage[]) => Promise<void>;

  // Stats
  private stats = {
    received: 0,
    validated: 0,
    rejected: 0,
  };

  constructor(
    private broker: string,
    private port: number,
    onBatchReady: (messages: SensorMessage[]) => Promise<void>
  ) {
    this.onBatchReady = onBatchReady;
  }

  /**
   * Connect to MQTT broker and subscribe to sensor topics
   */
  async connect(): Promise<void> {
    return new Promise((resolve, reject) => {
      console.log(`🔌 Connecting to MQTT broker: ${this.broker}:${this.port}`);

      this.client = mqtt.connect(`mqtt://${this.broker}:${this.port}`, {
        clientId: `ingestion-service-${Date.now()}`,
        clean: true,
        reconnectPeriod: 5000,
        connectTimeout: 10000,
      });

      this.client.on('connect', () => {
        console.log('✓ Connected to MQTT broker');

        // Subscribe to all sensor topics (wildcard)
        this.client!.subscribe('cvector/#', { qos: 1 }, (err) => {
          if (err) {
            console.error('❌ Failed to subscribe to topics:', err);
            reject(err);
          } else {
            console.log('✓ Subscribed to cvector/# (all sensor topics)');
            resolve();
          }
        });
      });

      this.client.on('error', (err) => {
        console.error('❌ MQTT connection error:', err);
        reject(err);
      });

      this.client.on('message', (topic, payload) => {
        this.handleMessage(topic, payload);
      });

      this.client.on('reconnect', () => {
        console.log('🔄 Reconnecting to MQTT broker...');
      });

      this.client.on('close', () => {
        console.log('🔌 MQTT connection closed');
      });
    });
  }

  /**
   * Handle incoming MQTT message
   */
  private handleMessage(topic: string, payload: Buffer): void {
    this.stats.received++;

    try {
      // Parse JSON payload
      const parsed = JSON.parse(payload.toString());

      // Validate against schema
      const validated = validateSensorMessage(parsed);

      if (validated) {
        this.stats.validated++;
        this.messageBuffer.push(validated);
      } else {
        this.stats.rejected++;
        // Dead-letter pattern: log invalid message but continue processing
        console.warn(`⚠️  Invalid message on ${topic} (total rejected: ${this.stats.rejected})`);
      }
    } catch (error) {
      this.stats.rejected++;
      console.error(`❌ Failed to parse message on ${topic}:`, error);
    }
  }

  /**
   * Flush message buffer and insert to database
   * Called periodically to implement batch processing
   */
  async flushBuffer(): Promise<number> {
    if (this.messageBuffer.length === 0) {
      return 0;
    }

    const messagesToInsert = [...this.messageBuffer];
    this.messageBuffer = []; // Clear buffer immediately to avoid blocking

    try {
      await this.onBatchReady(messagesToInsert);
      return messagesToInsert.length;
    } catch (error) {
      console.error('❌ Failed to process message batch:', error);
      // In production, might re-queue these or send to dead-letter queue
      return 0;
    }
  }

  /**
   * Get current stats (for observability)
   */
  getStats(): {
    received: number;
    validated: number;
    rejected: number;
    buffered: number;
  } {
    return {
      ...this.stats,
      buffered: this.messageBuffer.length,
    };
  }

  /**
   * Reset stats counters
   */
  resetStats(): void {
    this.stats = {
      received: 0,
      validated: 0,
      rejected: 0,
    };
  }

  /**
   * Disconnect from MQTT broker
   */
  async disconnect(): Promise<void> {
    if (this.client) {
      // Flush any remaining messages
      await this.flushBuffer();

      return new Promise((resolve) => {
        this.client!.end(false, {}, () => {
          console.log('✓ Disconnected from MQTT broker');
          resolve();
        });
      });
    }
  }
}
