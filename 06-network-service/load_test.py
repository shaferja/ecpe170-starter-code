#!/usr/bin/env python3
"""Concurrent localhost load test with reproducible summary metrics."""

from __future__ import annotations

import argparse
import csv
import json
import math
import platform
import socket
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from protocol import encode_message, make_query_request


SUMMARY_FIELDS = [
    "timestamp_utc",
    "label",
    "architecture",
    "python_version",
    "host",
    "port",
    "clients",
    "request_count",
    "success_count",
    "error_count",
    "elapsed_s",
    "p50_latency_ms",
    "p95_latency_ms",
    "throughput_rps",
    "timed_scope",
]

REQUEST_FIELDS = ["request_id", "connect_ms", "reply_ms", "latency_ms", "ok", "error"]


@dataclass(frozen=True)
class RequestResult:
    request_id: str
    connect_ms: float
    latency_ms: float
    ok: bool
    error: str | None

    @property
    def reply_ms(self) -> float:
        return self.latency_ms - self.connect_ms


def positive_int(value: str) -> int:
    parsed = int(value)
    if parsed <= 0:
        raise argparse.ArgumentTypeError("value must be positive")
    return parsed


def percentile(values: list[float], fraction: float) -> float:
    """Linear interpolation over sorted observations, including both endpoints."""
    if not values:
        return math.nan
    ordered = sorted(values)
    position = (len(ordered) - 1) * fraction
    lower = math.floor(position)
    upper = math.ceil(position)
    if lower == upper:
        return ordered[lower]
    weight = position - lower
    return ordered[lower] * (1.0 - weight) + ordered[upper] * weight


def run_request(host: str, port: int, sequence: int, timeout: float) -> RequestResult:
    request_id = f"load-{sequence:06d}"
    query = [1.0 + (sequence % 3) * 0.05, 2.0, 3.0]
    start = time.perf_counter()
    connected = None
    try:
        payload = encode_message(make_query_request(query, request_id))
        with socket.create_connection((host, port), timeout=timeout) as connection:
            connected = time.perf_counter()  # connect_ms ends here; reply_ms starts
            connection.sendall(payload)
            with connection.makefile("rb") as response_stream:
                response_line = response_stream.readline()
        if not response_line.endswith(b"\n"):
            raise RuntimeError("server closed without a complete response line")
        response = json.loads(response_line)
        latency_ms = (time.perf_counter() - start) * 1000.0
        expected_distance = (query[0] - 1.0) ** 2
        ok = (
            response.get("ok") is True
            and response.get("request_id") == request_id
            and response.get("best_index") == 1
            and isinstance(response.get("distance"), (int, float))
            and math.isclose(float(response["distance"]), expected_distance, rel_tol=1e-12, abs_tol=1e-12)
        )
        error = None if ok else str(response.get("error", "response_mismatch"))
    except Exception as exc:
        latency_ms = (time.perf_counter() - start) * 1000.0
        ok, error = False, type(exc).__name__
    connect_ms = latency_ms if connected is None else (connected - start) * 1000.0
    return RequestResult(request_id, connect_ms, latency_ms, ok, error)


def save_summary(path: Path, summary: dict[str, str]) -> str:
    """Add this run's row, or replace the earlier row that has the same label."""
    path.parent.mkdir(parents=True, exist_ok=True)
    rows: list[dict[str, str]] = []
    if path.exists() and path.stat().st_size > 0:
        with path.open(newline="", encoding="utf-8") as handle:
            rows = list(csv.DictReader(handle))
    action = "added"
    for index, row in enumerate(rows):
        if summary["label"] and row.get("label") == summary["label"]:
            rows[index] = summary
            action = "replaced"
            break
    else:
        rows.append(summary)
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=SUMMARY_FIELDS, restval="", extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)
    return action


def save_requests(path: Path, results: list[RequestResult]) -> None:
    """Write one row per request, slowest first, replacing any earlier file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(REQUEST_FIELDS)
        for result in sorted(results, key=lambda item: item.latency_ms, reverse=True):
            writer.writerow(
                [
                    result.request_id,
                    f"{result.connect_ms:.3f}",
                    f"{result.reply_ms:.3f}",
                    f"{result.latency_ms:.3f}",
                    result.ok,
                    result.error or "",
                ]
            )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=17000)
    parser.add_argument("--clients", type=positive_int, default=1)
    parser.add_argument("--requests", type=positive_int, default=40, help="total requests")
    parser.add_argument("--timeout", type=float, default=5.0)
    parser.add_argument("--csv", type=Path, help="save one summary row for this run in this CSV")
    parser.add_argument(
        "--label",
        default="",
        help="name this run; rerunning with the same label and --csv replaces that row instead of adding one",
    )
    parser.add_argument(
        "--requests-csv",
        type=Path,
        help="write each request's connect_ms, reply_ms, and latency_ms here, slowest first (replaces the file)",
    )
    args = parser.parse_args()

    started = time.perf_counter()
    results: list[RequestResult] = []
    with ThreadPoolExecutor(max_workers=args.clients) as executor:
        futures = [
            executor.submit(run_request, args.host, args.port, sequence, args.timeout)
            for sequence in range(args.requests)
        ]
        for future in as_completed(futures):
            results.append(future.result())
    elapsed_s = time.perf_counter() - started

    successes = [result for result in results if result.ok]
    errors = [result for result in results if not result.ok]
    latencies = [result.latency_ms for result in successes]
    p50 = percentile(latencies, 0.50)
    p95 = percentile(latencies, 0.95)
    throughput = len(successes) / elapsed_s if elapsed_s > 0.0 else 0.0
    timed_scope = "client connect+send, localhost service, receive+response parse; excludes server startup"

    if args.label:
        print(f"label={args.label}")
    print(f"clients={args.clients}")
    print(f"request_count={len(results)}")
    print(f"success_count={len(successes)}")
    print(f"error_count={len(errors)}")
    print(f"elapsed_s={elapsed_s:.6f}")
    print(f"p50_latency_ms={p50:.6f}")
    print(f"p95_latency_ms={p95:.6f}")
    print(f"throughput_rps={throughput:.3f}")
    print(f"timed_scope={timed_scope}")
    if errors:
        counts: dict[str, int] = {}
        for result in errors:
            key = result.error or "unknown"
            counts[key] = counts.get(key, 0) + 1
        print("errors=" + ",".join(f"{key}:{value}" for key, value in sorted(counts.items())))

    if args.csv:
        summary = {
            "timestamp_utc": datetime.now(timezone.utc).isoformat(),
            "label": args.label,
            "architecture": platform.machine(),
            "python_version": platform.python_version(),
            "host": args.host,
            "port": str(args.port),
            "clients": str(args.clients),
            "request_count": str(len(results)),
            "success_count": str(len(successes)),
            "error_count": str(len(errors)),
            "elapsed_s": f"{elapsed_s:.9f}",
            "p50_latency_ms": f"{p50:.9f}",
            "p95_latency_ms": f"{p95:.9f}",
            "throughput_rps": f"{throughput:.9f}",
            "timed_scope": timed_scope,
        }
        action = save_summary(args.csv, summary)
        print(f"csv={args.csv} ({action} row)")
    if args.requests_csv:
        save_requests(args.requests_csv, results)
        print(f"requests_csv={args.requests_csv}")
    return 0 if not errors else 2


if __name__ == "__main__":
    raise SystemExit(main())
