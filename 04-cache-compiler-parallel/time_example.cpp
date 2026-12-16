// Times the two functions in compiler_example.cpp.
//
// time_example.sh compiles compiler_example.cpp twice, at -O0 and at -O3, and
// links each copy with this file. This file is always built at -O2, so the only
// thing that differs between the two programs is the optimization level of the
// functions you inspect in the assembly files.
#include <algorithm>
#include <chrono>
#include <cstddef>
#include <cstdio>
#include <random>
#include <vector>

double squared_distance(const double* left, const double* right, std::size_t dimension);
std::size_t count_below(const double* values, std::size_t count, double threshold);

namespace {

constexpr std::size_t kSize = 4096;  // doubles per array: small enough to stay in cache
constexpr int kCalls = 20000;        // calls per trial
constexpr int kTrials = 5;           // the reported time is the median trial

template <typename Work>
double median_trial_ms(Work work) {
    work();  // warm-up call, not timed
    std::vector<double> trials;
    for (int trial = 0; trial < kTrials; ++trial) {
        const auto start = std::chrono::steady_clock::now();
        for (int call = 0; call < kCalls; ++call) {
            work();
        }
        const auto stop = std::chrono::steady_clock::now();
        trials.push_back(std::chrono::duration<double, std::milli>(stop - start).count());
    }
    std::sort(trials.begin(), trials.end());
    return trials[trials.size() / 2];
}

void report(const char* build, const char* function, double ms, const char* result) {
    const double elements = static_cast<double>(kSize) * kCalls;
    std::printf("%-6s %-17s %10.1f %15.2f   %s\n", build, function, ms, ms * 1e6 / elements, result);
}

}  // namespace

int main(int argc, char** argv) {
    const char* build = argc > 1 ? argv[1] : "?";

    std::mt19937_64 generator(170);
    std::uniform_real_distribution<double> uniform(0.0, 1.0);
    std::vector<double> left(kSize), right(kSize);
    for (std::size_t i = 0; i < kSize; ++i) {
        left[i] = uniform(generator);
        right[i] = uniform(generator);
    }

    volatile double distance_sink = 0.0;
    volatile std::size_t count_sink = 0;
    const double distance_ms = median_trial_ms(
        [&] { distance_sink = squared_distance(left.data(), right.data(), kSize); });
    const double count_ms = median_trial_ms(
        [&] { count_sink = count_below(left.data(), kSize, 0.5); });

    char distance_text[32];
    char count_text[32];
    std::snprintf(distance_text, sizeof distance_text, "%.6f", static_cast<double>(distance_sink));
    std::snprintf(count_text, sizeof count_text, "%zu", static_cast<std::size_t>(count_sink));
    report(build, "squared_distance", distance_ms, distance_text);
    report(build, "count_below", count_ms, count_text);
    return 0;
}
