#!/usr/bin/env python3
"""Compare compute-only vector-search batching and blocking choices.

Every row answers the same queries against the same database. Each timed
trial runs every block size and batch size once, in turn, so a slow moment
on the machine affects all of them alike. Each row reports the median of the
trials and the fastest and slowest trial, so you can see how much the time
moves between identical runs before you trust a difference.
"""

from __future__ import annotations

import argparse
import csv
import platform
import random
import statistics
import time
from pathlib import Path

TIMED_SCOPE = "compute only; excludes input generation, queue wait, and networking"
CSV_FIELDS = (
    "architecture",
    "vectors",
    "dim",
    "queries",
    "seed",
    "trials",
    "block_size",
    "batch_size",
    "median_compute_ms",
    "min_ms",
    "max_ms",
    "latency_per_query_ms",
    "throughput_qps",
    "checksum",
    "correct",
    "trial_ms",
    "timed_scope",
)


def positive_int(text: str) -> int:
    value = int(text)
    if value <= 0:
        raise argparse.ArgumentTypeError("value must be positive")
    return value


def size_list(text: str) -> list[int]:
    try:
        values = [positive_int(item.strip()) for item in text.split(",")]
    except (ValueError, argparse.ArgumentTypeError) as error:
        raise argparse.ArgumentTypeError("use comma-separated positive integers, no spaces") from error
    if len(set(values)) != len(values):
        raise argparse.ArgumentTypeError("list each size only once")
    return values


def make_inputs(vectors: int, dimension: int, queries: int, seed: int) -> tuple[list[list[float]], list[list[float]]]:
    rng = random.Random(seed)
    database = [
        [float(rng.randrange(-8, 9)) for _ in range(dimension)]
        for _ in range(vectors)
    ]
    query_data = [
        [float(rng.randrange(-8, 9)) for _ in range(dimension)]
        for _ in range(queries)
    ]
    return database, query_data


def search_batched(
    database: list[list[float]],
    queries: list[list[float]],
    batch_size: int,
    block_size: int,
) -> tuple[int, ...]:
    answers: list[int] = []
    for batch_start in range(0, len(queries), batch_size):
        batch = queries[batch_start : batch_start + batch_size]
        best_indices = [-1] * len(batch)
        best_distances = [float("inf")] * len(batch)

        for block_start in range(0, len(database), block_size):
            block = database[block_start : block_start + block_size]
            for offset, vector in enumerate(block):
                vector_index = block_start + offset
                for query_index, query in enumerate(batch):
                    distance = 0.0
                    for left, right in zip(vector, query):
                        difference = left - right
                        distance += difference * difference
                    if distance < best_distances[query_index]:
                        best_distances[query_index] = distance
                        best_indices[query_index] = vector_index

        answers.extend(best_indices)
    return tuple(answers)


def time_settings(
    database: list[list[float]],
    queries: list[list[float]],
    settings: list[tuple[int, int]],
    warmups: int,
    trials: int,
) -> tuple[dict[tuple[int, int], list[float]], dict[tuple[int, int], tuple[int, ...]]]:
    """Time each (block size, batch size) setting once per trial, taking them in turn."""
    answers: dict[tuple[int, int], tuple[int, ...]] = {}
    for _ in range(warmups):
        for block_size, batch_size in settings:
            answers[(block_size, batch_size)] = search_batched(database, queries, batch_size, block_size)

    elapsed_ms: dict[tuple[int, int], list[float]] = {setting: [] for setting in settings}
    for _ in range(trials):
        for block_size, batch_size in settings:
            start = time.perf_counter()
            answers[(block_size, batch_size)] = search_batched(database, queries, batch_size, block_size)
            elapsed_ms[(block_size, batch_size)].append((time.perf_counter() - start) * 1000.0)
    return elapsed_ms, answers


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--vectors", type=positive_int, default=512)
    parser.add_argument("--dim", type=positive_int, default=32)
    parser.add_argument("--queries", type=positive_int, default=64)
    parser.add_argument("--batch-sizes", type=size_list, default=[1, 4, 16])
    parser.add_argument(
        "--block-sizes", "--block-size", dest="block_sizes", type=size_list, default=[64],
        help="one block size, or several to compare in the same run",
    )
    parser.add_argument("--warmups", type=int, default=1)
    parser.add_argument("--trials", type=positive_int, default=7, help="timed runs of every setting")
    parser.add_argument("--seed", type=int, default=170)
    parser.add_argument("--csv", type=Path, help="also save the rows, with every trial time, to this CSV file")
    args = parser.parse_args()
    if args.warmups < 0:
        parser.error("--warmups cannot be negative")
    if args.csv is not None and not args.csv.parent.is_dir():
        parser.error(f"--csv folder does not exist: {args.csv.parent} (run mkdir -p first)")

    database, queries = make_inputs(args.vectors, args.dim, args.queries, args.seed)
    settings = [(block, batch) for block in args.block_sizes for batch in args.batch_sizes]
    elapsed_ms, answers = time_settings(database, queries, settings, args.warmups, args.trials)

    architecture = platform.machine()
    print(
        f"architecture={architecture} vectors={args.vectors} dim={args.dim} "
        f"queries={args.queries} seed={args.seed} trials={args.trials}"
    )
    print(f"timed_scope={TIMED_SCOPE}")
    print("block_size,batch_size,median_compute_ms,min_ms,max_ms,latency_per_query_ms,throughput_qps,checksum,correct")

    reference = answers[settings[0]]
    all_correct = True
    csv_rows = []
    for block_size, batch_size in settings:
        times = elapsed_ms[(block_size, batch_size)]
        median = statistics.median(times)
        answer = answers[(block_size, batch_size)]
        correct = answer == reference
        all_correct = all_correct and correct
        latency = median / args.queries
        throughput = args.queries / (median / 1000.0)
        checksum = sum((index + 1) * value for index, value in enumerate(answer))
        verdict = "PASS" if correct else "FAIL"
        print(
            f"{block_size},{batch_size},{median:.3f},{min(times):.3f},{max(times):.3f},"
            f"{latency:.6f},{throughput:.3f},{checksum},{verdict}"
        )
        csv_rows.append(
            {
                "architecture": architecture,
                "vectors": args.vectors,
                "dim": args.dim,
                "queries": args.queries,
                "seed": args.seed,
                "trials": args.trials,
                "block_size": block_size,
                "batch_size": batch_size,
                "median_compute_ms": f"{median:.3f}",
                "min_ms": f"{min(times):.3f}",
                "max_ms": f"{max(times):.3f}",
                "latency_per_query_ms": f"{latency:.6f}",
                "throughput_qps": f"{throughput:.3f}",
                "checksum": checksum,
                "correct": verdict,
                "trial_ms": " ".join(f"{value:.3f}" for value in times),
                "timed_scope": TIMED_SCOPE,
            }
        )

    if args.csv is not None:
        with args.csv.open("w", newline="", encoding="utf-8") as handle:
            writer = csv.DictWriter(handle, fieldnames=CSV_FIELDS)
            writer.writeheader()
            writer.writerows(csv_rows)
        print(f"Saved {len(csv_rows)} rows to {args.csv}")
    return 0 if all_correct else 1


if __name__ == "__main__":
    raise SystemExit(main())
