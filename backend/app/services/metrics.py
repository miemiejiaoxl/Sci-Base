import time
from dataclasses import dataclass, field
from collections import deque


@dataclass
class Metrics:
    _timestamps: deque = field(default_factory=lambda: deque(maxlen=100))
    total_processed: int = 0
    total_failed: int = 0

    def record_completion(self):
        self._timestamps.append(time.time())
        self.total_processed += 1

    def record_failure(self):
        self.total_failed += 1

    @property
    def rate_per_minute(self) -> float:
        if len(self._timestamps) < 2:
            return 0.0
        elapsed = self._timestamps[-1] - self._timestamps[0]
        if elapsed <= 0:
            return 0.0
        return (len(self._timestamps) - 1) / elapsed * 60

    def eta_seconds(self, remaining: int) -> float | None:
        rate = self.rate_per_minute
        if rate <= 0:
            return None
        return remaining / rate * 60


metrics = Metrics()
