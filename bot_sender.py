"""FlashGuard Phase 1 – Asynchronous Localhost Bot & Traffic Experiment Sender.

Connects strictly to 127.0.0.1 and enforces hard request-count and duration caps.
"""

from __future__ import annotations

import argparse
import asyncio
import random
import sys
import time
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urlparse

import aiohttp

from config import DEFAULT_CONFIG


@dataclass
class ScenarioPreset:
    key: str
    name: str
    scenario_id: str
    label: str
    clients: int
    max_requests: int
    duration_seconds: float
    min_delay_seconds: float
    max_delay_seconds: float
    endpoints: list[tuple[str, str]]
    client_prefix: str


SCENARIO_PRESETS: dict[str, ScenarioPreset] = {
    "A": ScenarioPreset(
        key="A",
        name="Scenario A – Normal Traffic",
        scenario_id="scenario_a_normal",
        label="normal",
        clients=3,
        max_requests=25,
        duration_seconds=12.0,
        min_delay_seconds=0.8,
        max_delay_seconds=1.6,
        endpoints=[
            ("GET", "/api/products"),
            ("GET", "/api/products/1"),
            ("GET", "/api/products/2"),
            ("GET", "/api/flash-sale"),
        ],
        client_prefix="normal-client",
    ),
    "B": ScenarioPreset(
        key="B",
        name="Scenario B – Individual Bot Traffic",
        scenario_id="scenario_b_individual_bot",
        label="bot",
        clients=1,
        max_requests=40,
        duration_seconds=12.0,
        min_delay_seconds=0.25,
        max_delay_seconds=0.32,
        endpoints=[
            ("GET", "/api/products"),
            ("GET", "/api/products/1"),
            ("GET", "/api/products/3"),
            ("GET", "/api/flash-sale"),
        ],
        client_prefix="single-bot",
    ),
    "C": ScenarioPreset(
        key="C",
        name="Scenario C – Coordinated Flash-Sale Bot Traffic",
        scenario_id="scenario_c_coordinated_bots",
        label="bot",
        clients=DEFAULT_CONFIG.max_concurrent_bot_clients,
        max_requests=DEFAULT_CONFIG.max_requests_per_experiment,
        duration_seconds=DEFAULT_CONFIG.max_experiment_duration_seconds,
        min_delay_seconds=0.04,
        max_delay_seconds=0.09,
        endpoints=[
            ("GET", "/api/flash-sale"),
        ],
        client_prefix="flash-bot",
    ),
}


@dataclass
class ExperimentStats:
    total_sent: int = 0
    successful_2xx: int = 0
    rejected_503: int = 0
    other_errors: int = 0
    latencies_ms: list[float] = field(default_factory=list)


def validate_localhost_url(base_url: str) -> str:
    """Ensure traffic is strictly restricted to 127.0.0.1."""
    parsed = urlparse(base_url.strip())
    if parsed.scheme not in ("http", "https"):
        raise ValueError(f"Unsupported URL scheme '{parsed.scheme}'. Use http://127.0.0.1:<port>.")
    if parsed.hostname != "127.0.0.1":
        raise ValueError(
            f"Safety block: target host '{parsed.hostname}' is forbidden. "
            "bot_sender.py connects ONLY to 127.0.0.1."
        )
    return base_url.rstrip("/")


class RequestBudget:
    """Async-safe request counter enforcing strict max_requests and deadline."""

    def __init__(self, max_requests: int, deadline: float) -> None:
        self.max_requests = max_requests
        self.deadline = deadline
        self.issued = 0
        self._lock = asyncio.Lock()

    async def acquire(self) -> int | None:
        async with self._lock:
            if time.monotonic() >= self.deadline:
                return None
            if self.issued >= self.max_requests:
                return None
            self.issued += 1
            return self.issued


async def run_client_worker(
    *,
    worker_index: int,
    base_url: str,
    preset: ScenarioPreset,
    budget: RequestBudget,
    stats: ExperimentStats,
    stats_lock: asyncio.Lock,
    min_delay: float,
    max_delay: float,
    include_buy: bool,
    verbose: bool,
) -> None:
    client_id = f"{preset.client_prefix}-{worker_index:02d}"
    timeout = aiohttp.ClientTimeout(total=5.0)
    headers = {
        "X-Client-ID": client_id,
        "X-Experiment-Scenario": preset.scenario_id,
        "X-Traffic-Label": preset.label,
    }

    endpoints = list(preset.endpoints)
    if include_buy and preset.key == "C":
        endpoints = [("GET", "/api/flash-sale"), ("POST", "/api/flash-sale/buy")]

    async with aiohttp.ClientSession(timeout=timeout, headers=headers) as session:
        while True:
            seq = await budget.acquire()
            if seq is None:
                break

            method, path = random.choice(endpoints)
            url = f"{base_url}{path}"
            req_start = time.perf_counter()
            status_display: str
            status_code = 0

            try:
                if method == "POST":
                    payload = {"product_id": random.choice([1, 2, 3]), "quantity": 1}
                    async with session.post(url, json=payload) as resp:
                        await resp.read()
                        status_code = resp.status
                else:
                    async with session.get(url) as resp:
                        await resp.read()
                        status_code = resp.status
                status_display = str(status_code)
            except (aiohttp.ClientError, asyncio.TimeoutError) as exc:
                status_display = f"ERR({type(exc).__name__})"

            latency_ms = (time.perf_counter() - req_start) * 1000.0

            async with stats_lock:
                stats.total_sent += 1
                stats.latencies_ms.append(latency_ms)
                if 200 <= status_code < 300:
                    stats.successful_2xx += 1
                elif status_code == 503:
                    stats.rejected_503 += 1
                else:
                    stats.other_errors += 1

            if verbose:
                print(
                    f"[{seq:03d}] {client_id:<16} {method:<4} {path:<22} "
                    f"-> HTTP {status_display:<5} ({latency_ms:6.2f} ms)"
                )

            remaining_time = budget.deadline - time.monotonic()
            if remaining_time <= 0:
                break
            delay = random.uniform(min_delay, max_delay) if max_delay > 0 else 0.0
            if delay > 0:
                await asyncio.sleep(min(delay, remaining_time))


async def check_server_reachable(base_url: str) -> dict[str, Any]:
    timeout = aiohttp.ClientTimeout(total=3.0)
    async with aiohttp.ClientSession(timeout=timeout) as session:
        async with session.get(f"{base_url}/health") as resp:
            resp.raise_for_status()
            return await resp.json()


async def run_scenario(
    *,
    preset: ScenarioPreset,
    base_url: str,
    clients: int,
    max_requests: int,
    duration_seconds: float,
    min_delay: float,
    max_delay: float,
    include_buy: bool,
    verbose: bool,
) -> ExperimentStats:
    print("=" * 72)
    print(f"Starting {preset.name}")
    print(
        f"Target: {base_url} | Clients: {clients} | Max Requests: {max_requests} | "
        f"Max Duration: {duration_seconds:.1f}s | Label: {preset.label}"
    )
    print("=" * 72)

    health = await check_server_reachable(base_url)
    print(
        f"Pre-flight /health -> status={health.get('status')} "
        f"(window={health.get('window_request_count')}/{health.get('request_threshold')})"
    )

    started = time.monotonic()
    deadline = started + duration_seconds
    budget = RequestBudget(max_requests=max_requests, deadline=deadline)
    stats = ExperimentStats()
    stats_lock = asyncio.Lock()

    workers = [
        asyncio.create_task(
            run_client_worker(
                worker_index=i + 1,
                base_url=base_url,
                preset=preset,
                budget=budget,
                stats=stats,
                stats_lock=stats_lock,
                min_delay=min_delay,
                max_delay=max_delay,
                include_buy=include_buy,
                verbose=verbose,
            )
        )
        for i in range(clients)
    ]

    await asyncio.gather(*workers)
    elapsed = time.monotonic() - started
    avg_lat = sum(stats.latencies_ms) / len(stats.latencies_ms) if stats.latencies_ms else 0.0
    achieved_rps = stats.total_sent / elapsed if elapsed > 0 else 0.0

    print("-" * 72)
    print(f"Completed: {preset.name}")
    print(f"  Total Requests : {stats.total_sent}")
    print(f"  Successful 2xx : {stats.successful_2xx}")
    print(f"  Rejected (503) : {stats.rejected_503}")
    print(f"  Other Errors   : {stats.other_errors}")
    print(f"  Elapsed Time   : {elapsed:.2f} s")
    print(f"  Throughput     : {achieved_rps:.2f} req/s")
    print(f"  Avg Latency    : {avg_lat:.2f} ms")
    print("-" * 72)
    return stats


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="FlashGuard Phase 1 – Controlled Localhost Bot Traffic Simulator"
    )
    parser.add_argument(
        "--scenario",
        choices=["A", "B", "C", "all"],
        default="C",
        help="Traffic scenario: A (normal), B (single bot), C (coordinated bots), or all.",
    )
    parser.add_argument(
        "--base-url",
        default=f"http://{DEFAULT_CONFIG.host}:{DEFAULT_CONFIG.port}",
        help="Target server URL (must be http://127.0.0.1:<port>).",
    )
    parser.add_argument(
        "--clients",
        type=int,
        default=None,
        help=f"Concurrent clients (capped at {DEFAULT_CONFIG.max_concurrent_bot_clients}).",
    )
    parser.add_argument(
        "--max-requests",
        type=int,
        default=None,
        help=f"Maximum requests for the run (capped at {DEFAULT_CONFIG.max_requests_per_experiment}).",
    )
    parser.add_argument(
        "--duration",
        type=float,
        default=None,
        help=f"Maximum duration in seconds (capped at {DEFAULT_CONFIG.max_experiment_duration_seconds}s).",
    )
    parser.add_argument(
        "--delay",
        type=float,
        default=None,
        help="Fixed per-client delay between requests in seconds (overrides preset jitter).",
    )
    parser.add_argument(
        "--include-buy",
        action="store_true",
        help="Include POST /api/flash-sale/buy requests in Scenario C.",
    )
    parser.add_argument(
        "--quiet",
        action="store_true",
        help="Suppress per-request output lines and print only summary statistics.",
    )
    return parser.parse_args(argv)


async def async_main(args: argparse.Namespace) -> int:
    try:
        base_url = validate_localhost_url(args.base_url)
    except ValueError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2

    scenarios = ["A", "B", "C"] if args.scenario == "all" else [args.scenario]

    try:
        for idx, key in enumerate(scenarios):
            preset = SCENARIO_PRESETS[key]
            clients = preset.clients if args.clients is None else args.clients
            clients = max(1, min(clients, DEFAULT_CONFIG.max_concurrent_bot_clients))

            max_requests = preset.max_requests if args.max_requests is None else args.max_requests
            max_requests = max(1, min(max_requests, DEFAULT_CONFIG.max_requests_per_experiment))

            duration = preset.duration_seconds if args.duration is None else args.duration
            duration = max(1.0, min(duration, DEFAULT_CONFIG.max_experiment_duration_seconds))

            if args.delay is not None:
                min_delay = max(0.0, args.delay)
                max_delay = min_delay
            else:
                min_delay = preset.min_delay_seconds
                max_delay = preset.max_delay_seconds

            await run_scenario(
                preset=preset,
                base_url=base_url,
                clients=clients,
                max_requests=max_requests,
                duration_seconds=duration,
                min_delay=min_delay,
                max_delay=max_delay,
                include_buy=args.include_buy,
                verbose=not args.quiet,
            )

            if idx < len(scenarios) - 1:
                print("Pausing 2 seconds before next scenario...\n")
                await asyncio.sleep(2.0)

    except aiohttp.ClientError as exc:
        print(
            f"Connection error talking to {base_url}: {exc}\n"
            "Make sure the FastAPI server is running (`python app.py` or `uvicorn app:app`).",
            file=sys.stderr,
        )
        return 1

    return 0


def main() -> int:
    args = parse_args()
    return asyncio.run(async_main(args))


if __name__ == "__main__":
    raise SystemExit(main())
