#!/bin/sh
set -eu
cd "$(dirname "$0")/.."
out=$(mktemp -d)
trap 'rm -f "$out/test_node" "$out/test_bridge" "$out/test_periodic_schedule"; rmdir "$out"' EXIT
for test in test_node test_bridge; do
  "${CC:-cc}" -std=c11 -pedantic -Wall -Wextra -Werror -O2 -ICore/Inc \
    "tests/$test.c" Core/Src/bench.c Core/Src/bench_bridge.c -o "$out/$test"
  "$out/$test"
done
"${CC:-cc}" -std=c11 -pedantic -Wall -Wextra -Werror -O2 -Iperiodic \
  tests/test_periodic_schedule.c -o "$out/test_periodic_schedule"
"$out/test_periodic_schedule"
node tests/test_sim.js
node tests/test_coordinator.js
node tests/test_uart_network.js
python3 tests/test_inventory.py
python3 tools/export_periodic.py
python3 tests/test_periodic_folders.py
