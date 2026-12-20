"""Centralized configuration for FlashGuard Phase 1."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
EXPERIMENTS_DIR = DATA_DIR / "experiments"
TEMPLATES_DIR = BASE_DIR / "templates"
STATIC_DIR = BASE_DIR / "static"
DB_PATH = DATA_DIR / "flashguard.db"


def _env_int(name: str, default: int) -> int:
    raw = os.getenv(name)
    if raw is None:
        return default
    try:
        return int(raw)
    except ValueError:
        return default


def _env_float(name: str, default: float) -> float:
    raw = os.getenv(name)
    if raw is None:
        return default
    try:
        return float(raw)
    except ValueError:
        return default


@dataclass
class FlashGuardConfig:
    """Configurable experimental defaults for server monitoring and bot simulation."""

    host: str = os.getenv("FLASHGUARD_HOST", "127.0.0.1")
    port: int = _env_int("FLASHGUARD_PORT", 8000)

    # Backend monitoring & overload simulation defaults
    request_threshold: int = _env_int("FLASHGUARD_REQUEST_THRESHOLD", 50)
    time_window_seconds: float = _env_float("FLASHGUARD_TIME_WINDOW_SECONDS", 10.0)
    recovery_period_seconds: float = _env_float("FLASHGUARD_RECOVERY_PERIOD_SECONDS", 20.0)
    recovering_grace_seconds: float = _env_float("FLASHGUARD_RECOVERING_GRACE_SECONDS", 3.0)
    high_traffic_ratio: float = _env_float("FLASHGUARD_HIGH_TRAFFIC_RATIO", 0.6)

    # Bot experiment safety limits
    max_concurrent_bot_clients: int = _env_int("FLASHGUARD_MAX_BOT_CLIENTS", 10)
    max_requests_per_experiment: int = _env_int("FLASHGUARD_MAX_REQUESTS", 200)
    max_experiment_duration_seconds: float = _env_float("FLASHGUARD_MAX_DURATION_SECONDS", 15.0)


DEFAULT_CONFIG = FlashGuardConfig()
