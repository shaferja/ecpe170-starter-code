# Cache, Compiler Output, and CPU Parallelism Starter Packet

This packet supplies the runnable examples for Activities 13-17. Required work
uses portable C++20, Python 3, and GNU OpenMP on native AMD64 (`x86_64`) or ARM64
(`aarch64`) Ubuntu. Record `uname -m`, the compiler version, the exact command,
and the timed scope with every measurement. Exact timings and the best thread or
batch count will vary by VM.

The examples deliberately separate three kinds of evidence:

- `cache_bench.cpp` and `batch_benchmark.py` compare data-access and work-grouping
  choices; `plot_batch_sweep.py` graphs the batching results.
- `compiler_example.cpp` and `generate_assembly.sh` expose architecture-specific
  compiler output without requiring one instruction set; `time_example.sh` and
  `time_example.cpp` time the same functions at `-O0` and `-O3`.
- `search_parallel.cpp`, `race_reduction.cpp`, and `false_sharing.cpp` separate
  correct speedup, wrong answers caused by a race, and correct-but-slow sharing.

## Activity 13: cache locality

Compile once, then run the same arithmetic work in row-wise and strided order:

```bash
g++ -std=c++20 -O2 -Wall -Wextra -Wpedantic cache_bench.cpp -o cache_bench
./cache_bench --rows 16384 --cols 256 --trials 7
```

The program prints the problem size, matching checksums, and median milliseconds
for each access pattern. Record the architecture separately with `uname -m`. A matching checksum supports comparable
work; it does not by itself prove that the timing is noise-free. Try larger sizes
if both patterns fit comfortably in cache or produce nearly identical medians.

## Activity 14: batching and blocking

This pure-Python benchmark keeps the total query count and database fixed while
changing batch size and block size. Each timed trial runs every setting once, in
turn, so a slow moment on the VM affects every setting alike. Run it from your
personal activity copy, which has a `results` folder:

```bash
python3 batch_benchmark.py --vectors 512 --dim 32 --queries 64 \
  --batch-sizes 1,2,4,8,16,32,64 --block-sizes 64,128 --warmups 1 --trials 7 \
  --csv results/run2.csv
```

Each row reports the median, fastest (`min_ms`), and slowest (`max_ms`) trial in
milliseconds, compute latency per query, and throughput; `--csv` also saves every
trial time. This is a compute-only experiment: it excludes service queue wait,
networking, and input generation. Later service work must add those scopes before
making user-visible latency claims. A larger batch is not guaranteed to win in a
Python teaching harness; a flat or worse result is still evidence to explain, and
a difference smaller than the trials' spread is noise.

`plot_batch_sweep.py` graphs one or more saved CSV files into a PNG. It needs
Matplotlib, for example in a virtual environment inside your activity copy:

```bash
python3 -m venv .venv
source .venv/bin/activate
python3 -m pip install matplotlib
python3 plot_batch_sweep.py results/run1.csv results/run2.csv \
  --save results/batch-sweep.png
```

Each line is one block size from one file: dots are medians, and whiskers reach
the fastest and slowest trial. Where two whiskers overlap, that run cannot tell the
two settings apart.

## Activity 15: architecture-aware compiler output

Generate unoptimized and optimized assembly on the architecture of the current VM:

```bash
chmod +x generate_assembly.sh time_example.sh
./generate_assembly.sh
diff -u assembly/compiler_example_O0.s assembly/compiler_example_O3.s | less
```

The required command uses the compiler's native output syntax on both AMD64 and
ARM64. Interpret roles such as function boundary, loop, load/store, arithmetic,
comparison, branch, and register use. Do not expect identical mnemonics across
architectures, and do not treat assembly line count as runtime evidence.

Then time the same two functions at both optimization levels:

```bash
./time_example.sh
```

The script compiles `compiler_example.cpp` at `-O0` and at `-O3` and links each
copy with `time_example.cpp`, a timing program that is always built at `-O2`, so
only the optimization level of the inspected functions differs. Each program times
both functions on the same seeded random data (4,096 doubles per call, 20,000 calls
per trial, median of five trials) and prints the median milliseconds, nanoseconds
per element, and each function's result. The results should match between the two
builds. Object files and programs go in `timing/`.

Optional AMD64 enrichment only: on a VM where `uname -m` reports `x86_64`, run
`./generate_assembly.sh --intel` to create Intel-syntax files. This option rejects
ARM64 intentionally and is never required.

## Activity 16: serial and parallel vector search

GNU OpenMP is required for this example:

```bash
g++ -std=c++20 -O3 -Wall -Wextra -Wpedantic -fopenmp \
  search_parallel.cpp -o search_parallel
./search_parallel --vectors 200000 --dim 64 --trials 5 --threads 1,2,4
```

Every parallel row compares its best index and squared distance with the serial
answer before reporting speedup. Reduce `--vectors` for a smoke test. Do not use a
fast row whose correctness column says `FAIL`.

## Activity 17: races, reductions, and false sharing

Compile and run the correctness hazard separately from the performance hazard:

```bash
g++ -std=c++20 -O2 -Wall -Wextra -Wpedantic -fopenmp \
  race_reduction.cpp -o race_reduction
./race_reduction --items 1000000 --repeats 5 --threads 4

g++ -std=c++20 -O2 -Wall -Wextra -Wpedantic -fopenmp \
  false_sharing.cpp -o false_sharing
./false_sharing --iterations 5000000 --trials 5 --threads 4
```

`race_reduction` contains an intentionally unsafe shared update for observation;
the reduction result is the correctness reference. One lucky correct race result
does not make the code safe. `false_sharing` compares compact per-thread counters
with counters separated onto 64-byte boundaries. Each counter is a `std::atomic` so
every increment must update its cache line; each thread still owns its own counter,
so there is no race. Both versions should be correct;
only timing may differ, and noisy or reversed results should be reported honestly.
