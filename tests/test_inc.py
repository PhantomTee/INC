"""INC core tests. Run: python -m pytest -q  (or python -m unittest)."""
import unittest

from inc.alerts import AlertManager
from inc.calibration import DriverCalibration
from inc.fusion import DrowsinessEngine, FrameSignals, Level
from inc.geometry import eye_aspect_ratio, mouth_aspect_ratio
from inc.reliability import FrameQuality, assess_reliability

FPS = 15


def drive(engine, seconds, start_t, **kwargs):
    """Feed constant signals; return (last assessment, next timestamp)."""
    last = None
    t = start_t
    for _ in range(int(seconds * FPS)):
        last = engine.update(FrameSignals(timestamp=t, **kwargs))
        t += 1.0 / FPS
    return last, t


def calibrated_engine(open_ear=0.31):
    engine = DrowsinessEngine()
    _, t = drive(engine, 4, 0.0, ear=open_ear)
    assert engine.calibration.ready
    return engine, t


class GeometryTests(unittest.TestCase):
    def test_open_eye_ear_exceeds_closed_eye_ear(self):
        open_eye = [(0, 0), (2, -3), (6, -3), (10, 0), (6, 3), (2, 3)]
        closed_eye = [(0, 0), (2, -0.4), (6, -0.4), (10, 0), (6, 0.4), (2, 0.4)]
        self.assertGreater(eye_aspect_ratio(open_eye), 0.4)
        self.assertLess(eye_aspect_ratio(closed_eye), 0.1)

    def test_yawn_mar_exceeds_closed_mouth_mar(self):
        yawn = [(0, 0), (2, -4), (5, -5), (8, -4), (10, 0), (8, 4), (5, 5), (2, 4)]
        shut = [(0, 0), (2, -0.5), (5, -0.6), (8, -0.5), (10, 0),
                (8, 0.5), (5, 0.6), (2, 0.5)]
        self.assertGreater(mouth_aspect_ratio(yawn), mouth_aspect_ratio(shut) * 3)


class CalibrationTests(unittest.TestCase):
    def test_threshold_adapts_to_driver(self):
        narrow = DriverCalibration(min_samples=10)
        wide = DriverCalibration(min_samples=10)
        for _ in range(10):
            narrow.observe(0.24)
            wide.observe(0.36)
        self.assertLess(narrow.closed_threshold, wide.closed_threshold)

    def test_blinks_do_not_drag_baseline(self):
        cal = DriverCalibration(min_samples=10)
        for _ in range(9):
            cal.observe(0.31)
        cal.observe(0.04)  # blink during calibration: rejected
        self.assertFalse(cal.ready)
        cal.observe(0.31)
        self.assertAlmostEqual(cal.baseline_ear, 0.31, places=2)


class ReliabilityTests(unittest.TestCase):
    def test_dark_and_faceless_frame_is_unusable(self):
        r = assess_reliability(FrameQuality(face_confidence=0.0, brightness=0.02))
        self.assertFalse(r.usable)
        self.assertIn("face_not_found", r.problems)

    def test_good_frame_is_usable(self):
        self.assertTrue(assess_reliability(FrameQuality()).usable)


class FusionTests(unittest.TestCase):
    def test_alert_driver_stays_alert(self):
        engine, t = calibrated_engine()
        last, _ = drive(engine, 10, t, ear=0.31, mar=0.15)
        self.assertEqual(last.level, Level.ALERT)

    def test_microsleep_is_critical(self):
        engine, t = calibrated_engine()
        last, _ = drive(engine, 3, t, ear=0.04)
        self.assertEqual(last.level, Level.CRITICAL)
        self.assertTrue(any("microsleep" in r or "eyes_closed" in r
                            for r in last.reasons))

    def test_repeated_yawns_raise_risk(self):
        engine, t = calibrated_engine()
        for _ in range(3):
            last, t = drive(engine, 3, t, ear=0.30, mar=0.72)
            _, t = drive(engine, 2, t, ear=0.30, mar=0.15)
        self.assertGreaterEqual(last.yawns_last_5min, 3)
        self.assertGreater(last.risk, 0)

    def test_covered_camera_is_unknown_not_drowsy(self):
        engine, t = calibrated_engine()
        last, _ = drive(
            engine, 5, t, ear=0.0,
            quality=FrameQuality(face_confidence=0.0, brightness=0.02),
        )
        self.assertEqual(last.level, Level.UNKNOWN)
        self.assertFalse(last.reliable)

    def test_eyes_off_road_flagged(self):
        engine, t = calibrated_engine()
        last, _ = drive(engine, 4, t, ear=0.31, gaze_ratio=0.92)
        self.assertIn("eyes_off_road", last.reasons)

    def test_head_nods_counted(self):
        engine, t = calibrated_engine()
        for _ in range(3):
            _, t = drive(engine, 1, t, ear=0.30, pitch_deg=25.0)
            last, t = drive(engine, 1, t, ear=0.30, pitch_deg=0.0)
        self.assertGreaterEqual(last.nods_last_5min, 3)


class AlertTests(unittest.TestCase):
    def test_cooldown_suppresses_repeats_but_not_escalation(self):
        sent = []

        class Sink:
            def send(self, a):
                sent.append(a.level)

        engine, t = calibrated_engine()
        manager = AlertManager(sinks=[Sink()])
        # Sustained closure: first CRITICAL alert sends, repeats cool down.
        for i in range(int(9 * FPS)):
            a = engine.update(FrameSignals(timestamp=t + i / FPS, ear=0.04))
            manager.handle(a)
        self.assertEqual(sent.count(Level.CRITICAL), 2)  # t=0 and after 5s cooldown


    def test_state_sinks_see_recovery_alert_sinks_do_not(self):
        # Hardware state sinks must hear ALERT after an alarm, or the
        # UNO Q sketch stays stuck on the alarm pattern. Alert sinks
        # stay cooldown-gated and never hear ALERT.
        alert_levels, state_levels = [], []

        class AlertSink:
            def send(self, a):
                alert_levels.append(a.level)

        class StateSink:
            def send(self, a):
                state_levels.append(a.level)

        engine, t = calibrated_engine()
        manager = AlertManager(sinks=[AlertSink()], state_sinks=[StateSink()])
        for seconds, ear in ((2, 0.31), (4, 0.04), (12, 0.31)):
            for i in range(int(seconds * FPS)):
                a = engine.update(
                    FrameSignals(timestamp=t + i / FPS, ear=ear))
                manager.handle(a)
            t += seconds
        self.assertIn(Level.CRITICAL, alert_levels)
        self.assertNotIn(Level.ALERT, alert_levels)
        self.assertIn(Level.CRITICAL, state_levels)
        self.assertEqual(state_levels[-1], Level.ALERT)


class ReceiverTests(unittest.TestCase):
    def test_signal_json_roundtrip(self):
        from inc.receiver import signals_from_json, signals_to_json

        original = FrameSignals(timestamp=12.5, ear=0.29, mar=0.4,
                                pitch_deg=10.0, yaw_deg=-5.0, gaze_ratio=0.7)
        parsed = signals_from_json(signals_to_json(original), 0.0)
        self.assertAlmostEqual(parsed.ear, 0.29)
        self.assertAlmostEqual(parsed.pitch_deg, 10.0)
        self.assertAlmostEqual(parsed.gaze_ratio, 0.7)

    def test_bad_datagram_rejected(self):
        from inc.receiver import signals_from_json

        with self.assertRaises((ValueError, KeyError)):
            signals_from_json(b"not json", 0.0)

    def test_uno_q_sink_degrades_off_board(self):
        from inc.uno_q import LEVEL_CODES, UnoQAlertSink

        sink = UnoQAlertSink()
        self.assertFalse(sink.on_board)  # test machine is not a UNO Q
        sink.heartbeat()  # must not raise
        self.assertEqual(LEVEL_CODES[Level.CRITICAL], 3)

    def test_uno_q_sink_forwards_changes_and_watchdog_refresh(self):
        # Every assessment arrives; the Bridge should get one message
        # per level change plus a refresh at least every 3 s, so the
        # sketch watchdog (10 s) never faults during steady ALERT.
        from dataclasses import replace

        from inc.uno_q import UnoQAlertSink

        sent = []

        class FakeBridge:
            @staticmethod
            def notify(name, code, risk):
                sent.append((name, code))

        engine, t = calibrated_engine()
        base = engine.update(FrameSignals(timestamp=t, ear=0.31))
        sink = UnoQAlertSink()
        sink._bridge = FakeBridge
        for offset in (0.0, 0.1, 1.0, 3.0, 3.1, 6.5):
            sink.send(replace(base, timestamp=t + offset))
        # t, t+3, t+6.5 refresh; the in-between frames are throttled.
        self.assertEqual(sent, [("inc_alert", 1)] * 3)
        sink.send(replace(base, timestamp=t + 6.6, level=Level.CRITICAL))
        sink.send(replace(base, timestamp=t + 6.7, level=Level.ALERT))
        self.assertEqual(sent[-2:], [("inc_alert", 3), ("inc_alert", 1)])


class WatchdogTests(unittest.TestCase):
    def _watchdog(self, clock):
        from inc.watchdog import InputWatchdog

        state_levels = []

        class StateSink:
            def send(self, a):
                state_levels.append(a)

        engine, t = calibrated_engine()
        manager = AlertManager(sinks=[], state_sinks=[StateSink()])
        watchdog = InputWatchdog(engine, manager, clock=lambda: clock[0])
        return watchdog, state_levels, t

    def test_stopped_stream_goes_unknown_not_frozen_alert(self):
        # Laptop sleeps / phone leaves WiFi: no more signals. The last
        # level was ALERT, so without the watchdog a dead camera would
        # look like a safe driver forever.
        clock = [100.0]
        watchdog, seen, t = self._watchdog(clock)
        watchdog.handle(FrameSignals(timestamp=t, ear=0.31))
        self.assertEqual(seen[-1].level, Level.ALERT)
        self.assertFalse(watchdog.check(now=102.9))
        self.assertTrue(watchdog.check(now=103.0))
        self.assertEqual(seen[-1].level, Level.UNKNOWN)
        self.assertIn("signal_lost:no_input", seen[-1].reasons)
        # Refresh is throttled to every 3 s, then repeats so hardware
        # state sinks keep hearing the fault.
        self.assertFalse(watchdog.check(now=105.0))
        self.assertTrue(watchdog.check(now=106.0))
        self.assertEqual(seen[-1].level, Level.UNKNOWN)

    def test_stream_recovery_clears_unknown(self):
        clock = [100.0]
        watchdog, seen, t = self._watchdog(clock)
        watchdog.handle(FrameSignals(timestamp=t, ear=0.31))
        self.assertTrue(watchdog.check(now=104.0))
        self.assertEqual(seen[-1].level, Level.UNKNOWN)
        clock[0] = 104.0
        for i in range(int(3 * FPS)):
            watchdog.handle(
                FrameSignals(timestamp=t + 4 + i / FPS, ear=0.31))
        self.assertEqual(seen[-1].level, Level.ALERT)
        self.assertFalse(watchdog.check(now=106.0))

    def test_no_camera_ever_connected_faults_after_startup_grace(self):
        clock = [0.0]
        watchdog, seen, _ = self._watchdog(clock)
        self.assertFalse(watchdog.check(now=14.9))
        self.assertTrue(watchdog.check(now=15.0))
        self.assertEqual(seen[-1].level, Level.UNKNOWN)


if __name__ == "__main__":
    unittest.main()
