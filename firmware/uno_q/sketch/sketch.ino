/*
 * INC alert firmware for the Arduino UNO Q microcontroller side
 * (STM32U585, C++ Arduino sketch).
 *
 * The Python side (Linux, Qualcomm QRB2210) runs the drowsiness
 * engine and calls inc_alert(level, risk) over the Arduino Bridge
 * whenever the level changes, plus inc_heartbeat() every few seconds.
 * This sketch owns the real-time outputs: buzzer, LED and vibration
 * motor, with non-blocking patterns so Bridge calls are never delayed.
 *
 * Failsafe: if the Python side stops heartbeating for 10 seconds
 * (crash, WiFi camera lost, Linux busy), the MCU raises its own fault
 * pattern. A dead detector must never look like a safe driver.
 *
 * Wiring (3.3 V logic on the MCU headers):
 *   Buzzer (active)  -> D8  (+ GND)
 *   LED + 220 ohm    -> D9  (+ GND)
 *   Vibration motor  -> D10 via transistor/MOSFET, never direct
 * Level codes: 0 calibrating, 1 alert, 2 drowsy, 3 critical, 4 unknown.
 */
#include <Arduino_RouterBridge.h>

constexpr int BUZZER_PIN = 8;
constexpr int LED_PIN = 9;
constexpr int VIBRATION_PIN = 10;
constexpr unsigned long HEARTBEAT_TIMEOUT_MS = 10000UL;

volatile int g_level = 0;
volatile int g_risk = 0;
volatile unsigned long g_last_heartbeat_ms = 0;
volatile bool g_heartbeat_seen = false;

// Linux -> MCU: new alert level. Runs in loop() context via provide_safe.
void inc_alert(int level, int risk) {
  g_level = level;
  g_risk = risk;
  g_last_heartbeat_ms = millis();
  g_heartbeat_seen = true;
}

// Linux -> MCU: Python engine is alive.
void inc_heartbeat() {
  g_last_heartbeat_ms = millis();
  g_heartbeat_seen = true;
}

static void set_outputs(bool buzzer, bool led, bool vibration) {
  digitalWrite(BUZZER_PIN, buzzer ? HIGH : LOW);
  digitalWrite(LED_PIN, led ? HIGH : LOW);
  digitalWrite(VIBRATION_PIN, vibration ? HIGH : LOW);
}

// Non-blocking pattern player: phase is derived from millis(), so the
// loop never sleeps and Bridge RPC stays responsive.
static void play_pattern(int level, unsigned long now_ms) {
  const unsigned long t = now_ms % 1000UL;  // 1 s pattern cycle
  switch (level) {
    case 3:  // critical: continuous buzzer + vibration, LED solid
      set_outputs(true, true, true);
      break;
    case 2:  // drowsy: two beeps + vibration pulses per second
      set_outputs(t < 150 || (t >= 300 && t < 450), t < 500,
                  t < 150 || (t >= 300 && t < 450));
      break;
    case 4:  // unknown / camera fault: slow single beep, LED blink
      set_outputs(t < 120, (now_ms / 500UL) % 2 == 0, false);
      break;
    case 0:  // calibrating: LED slow pulse, silent
      set_outputs(false, (now_ms / 1000UL) % 2 == 0, false);
      break;
    default:  // alert: everything off
      set_outputs(false, false, false);
      break;
  }
}

void setup() {
  pinMode(BUZZER_PIN, OUTPUT);
  pinMode(LED_PIN, OUTPUT);
  pinMode(VIBRATION_PIN, OUTPUT);
  set_outputs(false, false, false);
  Bridge.begin();
  Bridge.provide_safe("inc_alert", inc_alert);
  Bridge.provide_safe("inc_heartbeat", inc_heartbeat);
}

void loop() {
  const unsigned long now = millis();
  int level = g_level;
  if (g_heartbeat_seen && now - g_last_heartbeat_ms > HEARTBEAT_TIMEOUT_MS) {
    level = 4;  // Python side silent: fault pattern, not silence
  }
  play_pattern(level, now);
}
