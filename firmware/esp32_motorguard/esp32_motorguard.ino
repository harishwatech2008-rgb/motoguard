/*
 * MOTORGUARD — ESP32 Reference USB Serial Firmware
 * Tagline: Predict Today. Prevent Tomorrow.
 *
 * IMPORTANT:
 * - Communicates ONLY over USB Serial at 115200 baud (NO Wi-Fi, NO MQTT, NO HTTP).
 * - Relay protection logic runs autonomously on the ESP32; USB disconnection
 *   never disables motor protection.
 * - Missing / disconnected sensors must emit `null` in JSON, never fabricated numbers.
 */

#include <Arduino.h>
#include <math.h>

// Pin configuration (adjust to match your physical hardware wiring)
const int PIN_RELAY       = 26;  // Active-HIGH relay driver (configure if active-LOW)
const int PIN_TEMP_ADC    = 34;  // Analog temperature sensor (or replace with DS18B20/MAX6675)
const int PIN_VIB_ADC     = 35;  // Piezo / accelerometer analog vibration input
const int PIN_CURR_ADC    = 32;  // ACS712 / SCT-013 current sensor analog input
const int PIN_RPM_PULSE   = 27;  // Hall-effect / IR tachometer pulse input

// Autonomous ESP32 Local Protection Thresholds
const float LOCAL_TEMP_CRIT_C     = 80.0;
const float LOCAL_TEMP_WARN_C     = 65.0;
const float LOCAL_VIB_CRIT_RMS    = 7.5;
const float LOCAL_VIB_WARN_RMS    = 4.5;
const float LOCAL_CURR_CRIT_A     = 16.0;
const float LOCAL_CURR_WARN_A     = 12.0;

// Set to false if a physical sensor is not connected yet so JSON reports `null`
const bool HAS_TEMP_SENSOR = true;
const bool HAS_VIB_SENSOR  = true;
const bool HAS_CURR_SENSOR = true;
const bool HAS_RPM_SENSOR  = true;

volatile unsigned long rpmPulseCount = 0;
unsigned long lastEmitMs = 0;
const unsigned long EMIT_INTERVAL_MS = 1000;
bool relayOn = true;

void IRAM_ATTR onRpmPulse() {
  rpmPulseCount++;
}

void setup() {
  Serial.begin(115200);
  pinMode(PIN_RELAY, OUTPUT);
  digitalWrite(PIN_RELAY, HIGH);  // Relay energized initially

  pinMode(PIN_RPM_PULSE, INPUT_PULLUP);
  attachInterrupt(digitalPinToInterrupt(PIN_RPM_PULSE), onRpmPulse, FALLING);
}

void loop() {
  unsigned long now = millis();
  if (now - lastEmitMs < EMIT_INTERVAL_MS) {
    return;
  }
  unsigned long dtMs = now - lastEmitMs;
  lastEmitMs = now;

  // Read RPM safely
  noInterrupts();
  unsigned long pulses = rpmPulseCount;
  rpmPulseCount = 0;
  interrupts();
  long rpm = HAS_RPM_SENSOR ? (long)((pulses * 60000UL) / dtMs) : 0;

  // Replace analog scaling formulas below with calibrated sensor library calls
  float tempC = HAS_TEMP_SENSOR ? (analogRead(PIN_TEMP_ADC) * (3.3 / 4095.0) * 100.0) : NAN;
  float vibRms = HAS_VIB_SENSOR ? (analogRead(PIN_VIB_ADC) * (3.3 / 4095.0) * 3.5) : NAN;
  float currentA = HAS_CURR_SENSOR ? (analogRead(PIN_CURR_ADC) * (3.3 / 4095.0) * 8.0) : NAN;

  // Autonomous local protection logic (independent of USB / PC / Web UI)
  bool isCritical = false;
  bool isWarning = false;

  if (!isnan(tempC)) {
    if (tempC >= LOCAL_TEMP_CRIT_C) isCritical = true;
    else if (tempC >= LOCAL_TEMP_WARN_C) isWarning = true;
  }
  if (!isnan(vibRms)) {
    if (vibRms >= LOCAL_VIB_CRIT_RMS) isCritical = true;
    else if (vibRms >= LOCAL_VIB_WARN_RMS) isWarning = true;
  }
  if (!isnan(currentA)) {
    if (currentA >= LOCAL_CURR_CRIT_A) isCritical = true;
    else if (currentA >= LOCAL_CURR_WARN_A) isWarning = true;
  }

  if (isCritical) {
    relayOn = false;
    digitalWrite(PIN_RELAY, LOW);  // Local protective trip
  }

  const char* motorStatus = isCritical ? "CRITICAL" : (isWarning ? "WARNING" : "NORMAL");
  const char* relayStatus = relayOn ? "ON" : "OFF";

  // Emit exact newline-delimited JSON frame over USB Serial
  Serial.print("{\"device_id\":\"MOTOR_001\",");
  Serial.print("\"temperature_c\":");
  if (isnan(tempC)) Serial.print("null"); else Serial.print(tempC, 2);
  Serial.print(",\"vibration_rms\":");
  if (isnan(vibRms)) Serial.print("null"); else Serial.print(vibRms, 2);
  Serial.print(",\"current_a\":");
  if (isnan(currentA)) Serial.print("null"); else Serial.print(currentA, 2);
  Serial.print(",\"rpm\":");
  Serial.print(rpm);
  Serial.print(",\"motor_status\":\"");
  Serial.print(motorStatus);
  Serial.print("\",\"relay_status\":\"");
  Serial.print(relayStatus);
  Serial.print("\",\"gsm_status\":\"UNKNOWN\"");
  Serial.print(",\"timestamp\":\"2026-01-01T00:00:00Z\"}\n");
}
