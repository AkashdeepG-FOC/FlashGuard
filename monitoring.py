"""Request-rate monitoring, overload state machine, and system resource tracking."""

from __future__ import annotations

import threading
import time
from collections import defaultdict, deque
from dataclasses import dataclass
from datetime import datetime, timezone
from enum import Enum
from typing import Any

import psutil

from config import DEFAULT_CONFIG, FlashGuardConfig


class ServerStatus(str, Enum):
    NORMAL = "NORMAL"
    HIGH_TRAFFIC = "HIGH TRAFFIC"
    OVERLOAD_SIMULATED = "OVERLOAD SIMULATED"
    RECOVERING = "RECOVERING"


@dataclass
class RequestDecision:
    allowed: bool
    status: ServerStatus
    window_request_count: int
    client_request_count: int
    remaining_recovery_seconds: float
    reason: str


class TrafficMonitor:
    """Sliding-window request monitor that triggers simulated HTTP 503 overload."""

    def __init__(self, config: FlashGuardConfig = DEFAULT_CONFIG) -> None:
        self._lock = threading.Lock()
        self.request_threshold = config.request_threshold
        self.time_window_seconds = config.time_window_seconds
        self.recovery_period_seconds = config.recovery_period_seconds
        self.recovering_grace_seconds = config.recovering_grace_seconds
        self.high_traffic_ratio = config.high_traffic_ratio

        self._window_timestamps: deque[float] = deque()
        self._recent_1s_timestamps: deque[float] = deque()
        self._client_counts: dict[str, int] = defaultdict(int)

        self._overload_until: float | None = None
        self._recovering_until: float | None = None

        # Aggregate telemetry counters
        self.total_requests: int = 0
        self.successful_requests: int = 0
        self.rejected_requests: int = 0
        self.http_503_responses: int = 0
        self.total_response_time_ms: float = 0.0
        self.overload_events: int = 0
        self.started_at_monotonic: float = time.monotonic()

        # 1-second time-series buckets for live dashboard charts
        self._current_second_epoch: int = int(time.time())
        self._current_second_requests: int = 0
        self._current_second_503: int = 0
        self._current_second_latency_sum: float = 0.0
        self._current_second_latency_count: int = 0
        self._history: deque[dict[str, Any]] = deque(maxlen=90)

        # Prime psutil cpu_percent so first reading is non-blocking and meaningful
        psutil.cpu_percent(interval=None)

    def _prune_windows(self, now_mono: float) -> None:
        cutoff = now_mono - self.time_window_seconds
        while self._window_timestamps and self._window_timestamps[0] < cutoff:
            self._window_timestamps.popleft()

        cutoff_1s = now_mono - 1.0
        while self._recent_1s_timestamps and self._recent_1s_timestamps[0] < cutoff_1s:
            self._recent_1s_timestamps.popleft()

    def _advance_state(self, now_mono: float) -> ServerStatus:
        """Transition state automatically when overload or recovering timers elapse."""
        if self._overload_until is not None:
            if now_mono < self._overload_until:
                return ServerStatus.OVERLOAD_SIMULATED
            # Overload period elapsed -> enter brief RECOVERING grace state and reset window
            self._overload_until = None
            self._recovering_until = now_mono + self.recovering_grace_seconds
            self._window_timestamps.clear()
            return ServerStatus.RECOVERING

        if self._recovering_until is not None:
            if now_mono < self._recovering_until:
                return ServerStatus.RECOVERING
            self._recovering_until = None

        window_count = len(self._window_timestamps)
        high_watermark = max(1, int(self.request_threshold * self.high_traffic_ratio))
        if window_count >= high_watermark:
            return ServerStatus.HIGH_TRAFFIC
        return ServerStatus.NORMAL

    def _roll_history_buckets(self, now_mono: float) -> None:
        """Flush completed 1-second buckets into chart history so charts advance smoothly."""
        now_sec = int(time.time())
        if now_sec <= self._current_second_epoch:
            return

        self._prune_windows(now_mono)
        status = self._advance_state(now_mono)
        window_count = len(self._window_timestamps)

        # Flush the active second
        avg_lat = (
            self._current_second_latency_sum / self._current_second_latency_count
            if self._current_second_latency_count > 0
            else 0.0
        )
        self._history.append(
            {
                "label": datetime.fromtimestamp(self._current_second_epoch).strftime("%H:%M:%S"),
                "rps": self._current_second_requests,
                "window_count": window_count,
                "http_503": self._current_second_503,
                "avg_response_time_ms": round(avg_lat, 2),
                "status": status.value,
            }
        )

        # Fill quiet intermediate seconds (capped to maxlen to avoid long loops after sleep)
        gap = min(now_sec - self._current_second_epoch - 1, 89)
        start_fill = now_sec - gap
        for sec in range(start_fill, now_sec):
            self._history.append(
                {
                    "label": datetime.fromtimestamp(sec).strftime("%H:%M:%S"),
                    "rps": 0,
                    "window_count": window_count,
                    "http_503": 0,
                    "avg_response_time_ms": 0.0,
                    "status": status.value,
                }
            )

        self._current_second_epoch = now_sec
        self._current_second_requests = 0
        self._current_second_503 = 0
        self._current_second_latency_sum = 0.0
        self._current_second_latency_count = 0

    def evaluate_request(self, client_id: str) -> RequestDecision:
        """Evaluate an incoming protected request against the sliding-window threshold."""
        with self._lock:
            now_mono = time.monotonic()
            self._roll_history_buckets(now_mono)
            self._prune_windows(now_mono)

            self._client_counts[client_id] += 1
            client_count = self._client_counts[client_id]

            # Track incoming arrival rate regardless of overload outcome
            self._recent_1s_timestamps.append(now_mono)

            current_status = self._advance_state(now_mono)
            if current_status == ServerStatus.OVERLOAD_SIMULATED and self._overload_until is not None:
                remaining = max(0.0, self._overload_until - now_mono)
                return RequestDecision(
                    allowed=False,
                    status=ServerStatus.OVERLOAD_SIMULATED,
                    window_request_count=len(self._window_timestamps),
                    client_request_count=client_count,
                    remaining_recovery_seconds=round(remaining, 2),
                    reason="Server is in simulated overload recovery period.",
                )

            # Record timestamp in the sliding window and check threshold
            self._window_timestamps.append(now_mono)
            window_count = len(self._window_timestamps)

            if window_count > self.request_threshold:
                self._overload_until = now_mono + self.recovery_period_seconds
                self._recovering_until = None
                self.overload_events += 1
                return RequestDecision(
                    allowed=False,
                    status=ServerStatus.OVERLOAD_SIMULATED,
                    window_request_count=window_count,
                    client_request_count=client_count,
                    remaining_recovery_seconds=round(self.recovery_period_seconds, 2),
                    reason=(
                        f"Request threshold exceeded ({window_count} > {self.request_threshold} "
                        f"in {self.time_window_seconds:.0f}s window)."
                    ),
                )

            status_after = self._advance_state(now_mono)
            return RequestDecision(
                allowed=True,
                status=status_after,
                window_request_count=window_count,
                client_request_count=client_count,
                remaining_recovery_seconds=0.0,
                reason="OK",
            )

    def record_response(self, status_code: int, response_time_ms: float) -> None:
        """Record final response status and latency for aggregate metrics and charts."""
        with self._lock:
            now_mono = time.monotonic()
            self._roll_history_buckets(now_mono)

            self.total_requests += 1
            if 200 <= status_code < 400:
                self.successful_requests += 1
            else:
                self.rejected_requests += 1
            if status_code == 503:
                self.http_503_responses += 1
                self._current_second_503 += 1

            self.total_response_time_ms += response_time_ms
            self._current_second_requests += 1
            self._current_second_latency_sum += response_time_ms
            self._current_second_latency_count += 1

    def update_config(
        self,
        *,
        request_threshold: int | None = None,
        time_window_seconds: float | None = None,
        recovery_period_seconds: float | None = None,
    ) -> dict[str, Any]:
        with self._lock:
            if request_threshold is not None:
                self.request_threshold = max(5, min(int(request_threshold), 5000))
            if time_window_seconds is not None:
                self.time_window_seconds = max(1.0, min(float(time_window_seconds), 300.0))
            if recovery_period_seconds is not None:
                self.recovery_period_seconds = max(2.0, min(float(recovery_period_seconds), 300.0))
            return {
                "request_threshold": self.request_threshold,
                "time_window_seconds": self.time_window_seconds,
                "recovery_period_seconds": self.recovery_period_seconds,
            }

    def manual_reset(self, reset_counters: bool = False) -> dict[str, Any]:
        """Immediately restore NORMAL state and optionally clear experiment counters."""
        with self._lock:
            self._overload_until = None
            self._recovering_until = None
            self._window_timestamps.clear()
            self._recent_1s_timestamps.clear()

            if reset_counters:
                self._client_counts.clear()
                self.total_requests = 0
                self.successful_requests = 0
                self.rejected_requests = 0
                self.http_503_responses = 0
                self.total_response_time_ms = 0.0
                self.overload_events = 0
                self._history.clear()
                self._current_second_requests = 0
                self._current_second_503 = 0
                self._current_second_latency_sum = 0.0
                self._current_second_latency_count = 0

            return self._build_snapshot_locked()

    def _build_snapshot_locked(self) -> dict[str, Any]:
        now_mono = time.monotonic()
        self._roll_history_buckets(now_mono)
        self._prune_windows(now_mono)
        status = self._advance_state(now_mono)

        remaining_recovery = 0.0
        if status == ServerStatus.OVERLOAD_SIMULATED and self._overload_until is not None:
            remaining_recovery = max(0.0, self._overload_until - now_mono)
        elif status == ServerStatus.RECOVERING and self._recovering_until is not None:
            remaining_recovery = max(0.0, self._recovering_until - now_mono)

        avg_rt = (
            self.total_response_time_ms / self.total_requests if self.total_requests > 0 else 0.0
        )

        cpu_percent = psutil.cpu_percent(interval=None)
        vm = psutil.virtual_memory()

        # Combine completed history with current live second
        current_avg_lat = (
            self._current_second_latency_sum / self._current_second_latency_count
            if self._current_second_latency_count > 0
            else 0.0
        )
        live_point = {
            "label": datetime.fromtimestamp(self._current_second_epoch).strftime("%H:%M:%S"),
            "rps": self._current_second_requests,
            "window_count": len(self._window_timestamps),
            "http_503": self._current_second_503,
            "avg_response_time_ms": round(current_avg_lat, 2),
            "status": status.value,
        }
        history = list(self._history) + [live_point]

        return {
            "timestamp_utc": datetime.now(timezone.utc).isoformat(),
            "server_status": status.value,
            "total_requests": self.total_requests,
            "requests_per_second": len(self._recent_1s_timestamps),
            "successful_requests": self.successful_requests,
            "rejected_requests": self.rejected_requests,
            "http_503_responses": self.http_503_responses,
            "average_response_time_ms": round(avg_rt, 2),
            "window_request_count": len(self._window_timestamps),
            "request_threshold": self.request_threshold,
            "time_window_seconds": self.time_window_seconds,
            "recovery_period_seconds": self.recovery_period_seconds,
            "remaining_recovery_seconds": round(remaining_recovery, 1),
            "overload_events": self.overload_events,
            "cpu_usage_percent": round(cpu_percent, 1),
            "ram_usage_percent": round(vm.percent, 1),
            "ram_used_gb": round(vm.used / (1024**3), 2),
            "ram_total_gb": round(vm.total / (1024**3), 2),
            "uptime_seconds": round(now_mono - self.started_at_monotonic, 1),
            "history": history[-60:],
        }

    def get_snapshot(self) -> dict[str, Any]:
        with self._lock:
            return self._build_snapshot_locked()
