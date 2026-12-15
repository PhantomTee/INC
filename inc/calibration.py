"""Per-driver adaptive calibration.

Fixed EAR thresholds are the most common failure in open-source
drowsiness detectors: one person's open eye is another person's
half-closed eye, and glasses, camera angle and seating position move
the baseline again. INC instead spends its first seconds learning the
driver's own open-eye EAR and sets the closure threshold relative to
that baseline.
"""
from __future__ import annotations

import statistics
from dataclasses import dataclass, field


@dataclass
class DriverCalibration:
    """Collects open-eye EAR samples, then derives thresholds."""

    min_samples: int = 45  # about 3 seconds at 15 fps
    closure_fraction: float = 0.72  # closed = below 72% of baseline
    _samples: list[float] = field(default_factory=list)
    baseline_ear: float | None = None

    @property
    def ready(self) -> bool:
        return self.baseline_ear is not None

    @property
    def progress(self) -> float:
        if self.ready:
            return 1.0
        return min(1.0, len(self._samples) / self.min_samples)

    def observe(self, ear: float, reliable: bool = True) -> bool:
        """Feed one EAR sample. Returns True once calibration locks.

        Only reliable frames count, and obvious blinks (very low EAR)
        are rejected so a blink during calibration cannot drag the
        baseline down.
        """
        if self.ready or not reliable:
            return self.ready
        if ear < 0.12:  # almost certainly a blink or a lost landmark
            return False
        self._samples.append(ear)
        if len(self._samples) >= self.min_samples:
            # Median, not mean: a few half-blinks should not move it.
            self.baseline_ear = statistics.median(self._samples)
            return True
        return False

    @property
    def closed_threshold(self) -> float:
        """EAR below this counts as eyes closed for this driver."""
        if self.baseline_ear is None:
            return 0.21  # population default until calibrated
        return min(0.28, max(0.13, self.baseline_ear * self.closure_fraction))

    def reset(self) -> None:
        self._samples.clear()
        self.baseline_ear = None
