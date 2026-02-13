import { Pool, PoolClient } from 'pg';
import { SensorMessage } from './schema-validator';

/**
 * Database Writer - Handles batch inserts to TimescaleDB
 *
 * Key features:
 * - Batch inserts for performance (collect messages, insert in bulk)
 * - Idempotency via ON CONFLICT DO NOTHING (uses unique constraint)
 * - Connection pooling for efficiency
 */

export class DatabaseWriter {
  private pool: Pool;

  constructor(connectionString: string) {
    this.pool = new Pool({
      connectionString,
      max: 10, // Connection pool size
      idleTimeoutMillis: 30000,
      connectionTimeoutMillis: 2000,
    });

    // Test connection on startup
    this.pool.on('connect', () => {
      console.log('✓ Database connection established');
    });

    this.pool.on('error', (err) => {
      console.error('❌ Database pool error:', err);
    });
  }

  /**
   * Insert a batch of sensor readings
   *
   * Uses multi-row INSERT for performance
   * ON CONFLICT DO NOTHING provides idempotency (duplicate messages are silently skipped)
   */
  async insertBatch(messages: SensorMessage[]): Promise<number> {
    if (messages.length === 0) {
      return 0;
    }

    const client = await this.pool.connect();

    try {
      // Build multi-row INSERT statement
      // Format: INSERT INTO sensor_readings (time, facility_id, asset_id, ...) VALUES ($1, $2, ...), ($7, $8, ...), ...
      const valuesClauses: string[] = [];
      const values: any[] = [];
      let paramIndex = 1;

      for (const msg of messages) {
        valuesClauses.push(
          `($${paramIndex}, $${paramIndex + 1}, $${paramIndex + 2}, $${paramIndex + 3}, $${paramIndex + 4}, $${paramIndex + 5}, $${paramIndex + 6})`
        );

        values.push(
          msg.timestamp, // time (TIMESTAMPTZ)
          msg.facility_id, // facility_id (UUID)
          msg.asset_id, // asset_id
          msg.metric_name, // metric_name
          msg.value, // value
          msg.unit, // unit
          msg.quality // quality
        );

        paramIndex += 7;
      }

      const query = `
        INSERT INTO sensor_readings (time, facility_id, asset_id, metric_name, value, unit, quality)
        VALUES ${valuesClauses.join(', ')}
        ON CONFLICT (time, facility_id, asset_id, metric_name) DO NOTHING
      `;

      const result = await client.query(query, values);

      // rowCount tells us how many were actually inserted (excludes duplicates)
      return result.rowCount || 0;
    } catch (error) {
      console.error('❌ Database insert error:', error);
      throw error;
    } finally {
      client.release();
    }
  }

  /**
   * Test database connectivity
   */
  async testConnection(): Promise<boolean> {
    const client = await this.pool.connect();
    try {
      const result = await client.query('SELECT NOW() as now, version() as version');
      console.log('✓ Database test query successful:', {
        timestamp: result.rows[0].now,
        version: result.rows[0].version.split(' ')[0] + ' ' + result.rows[0].version.split(' ')[1],
      });
      return true;
    } catch (error) {
      console.error('❌ Database test query failed:', error);
      return false;
    } finally {
      client.release();
    }
  }

  /**
   * Get recent insert stats (for observability)
   */
  async getRecentStats(): Promise<{
    total_rows: number;
    latest_timestamp: Date | null;
  }> {
    const client = await this.pool.connect();
    try {
      const result = await client.query(`
        SELECT
          COUNT(*) as total_rows,
          MAX(time) as latest_timestamp
        FROM sensor_readings
        WHERE time > NOW() - INTERVAL '5 minutes'
      `);

      return {
        total_rows: parseInt(result.rows[0].total_rows),
        latest_timestamp: result.rows[0].latest_timestamp,
      };
    } finally {
      client.release();
    }
  }

  /**
   * Close all database connections
   */
  async close(): Promise<void> {
    await this.pool.end();
    console.log('✓ Database pool closed');
  }
}
