#!/usr/bin/env bash
set -euo pipefail

script_dir="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
cd "$script_dir"

if [[ $# -ne 0 ]]; then
    echo "usage: ./time_example.sh" >&2
    exit 2
fi

architecture="$(uname -m)"
case "$architecture" in
    x86_64|amd64)
        architecture_label="AMD64"
        ;;
    aarch64|arm64)
        architecture_label="ARM64"
        ;;
    *)
        architecture_label="unrecognized architecture"
        ;;
esac

cxx="${CXX:-g++}"
output_dir="timing"
mkdir -p "$output_dir"

# Build compiler_example.cpp at each optimization level, with the same options
# generate_assembly.sh uses, then link each copy with the same -O2 timing program.
for level in O0 O3; do
    "$cxx" -std=c++20 "-$level" -c compiler_example.cpp \
        -o "$output_dir/compiler_example_$level.o"
    "$cxx" -std=c++20 -O2 time_example.cpp "$output_dir/compiler_example_$level.o" \
        -o "$output_dir/time_$level"
done

echo "architecture=$architecture ($architecture_label)"
echo "compiler=$($cxx --version | head -n 1)"
echo "work=4096 doubles per call, 20000 calls per trial, median of 5 trials"
printf '%-6s %-17s %10s %15s   %s\n' build function median_ms ns_per_element result
"./$output_dir/time_O0" -O0
"./$output_dir/time_O3" -O3
