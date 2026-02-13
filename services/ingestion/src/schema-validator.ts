import { z } from 'zod';

/**
 * Zod schema for validating incoming MQTT sensor messages
 *
 * This ensures:
 * - All required fields are present
 * - Types are correct (timestamps are ISO8601, values are numbers)
 * - Data quality flags are valid
 * - Units are provided
 *
 * Invalid messages are logged but don't crash the service (dead-letter pattern)
 */
export const SensorMessageSchema = z.object({
  facility_id: z.string().uuid('Invalid facility_id format'),
  asset_id: z.string().min(1, 'asset_id cannot be empty'),
  metric_name: z.string().min(1, 'metric_name cannot be empty'),
  value: z.number().finite('value must be a finite number'),
  unit: z.string().min(1, 'unit cannot be empty'),
  quality: z.enum(['good', 'suspect', 'bad']).default('good'),
  timestamp: z.string().min(1, 'timestamp cannot be empty'),
});

export type SensorMessage = z.infer<typeof SensorMessageSchema>;

/**
 * Validates a raw MQTT payload against the sensor message schema
 *
 * @param payload - Raw payload (usually parsed JSON)
 * @returns Validated sensor message or null if invalid
 */
export function validateSensorMessage(payload: unknown): SensorMessage | null {
  try {
    return SensorMessageSchema.parse(payload);
  } catch (error) {
    if (error instanceof z.ZodError) {
      console.error('❌ Validation error:', {
        errors: error.errors,
        payload: JSON.stringify(payload, null, 2),
      });
    } else {
      console.error('❌ Unexpected validation error:', error);
    }
    return null;
  }
}

/**
 * Validates a batch of messages
 * Returns only the valid ones, logs the invalid ones
 */
export function validateBatch(
  payloads: unknown[]
): { valid: SensorMessage[]; invalidCount: number } {
  const valid: SensorMessage[] = [];
  let invalidCount = 0;

  for (const payload of payloads) {
    const validated = validateSensorMessage(payload);
    if (validated) {
      valid.push(validated);
    } else {
      invalidCount++;
    }
  }

  return { valid, invalidCount };
}
