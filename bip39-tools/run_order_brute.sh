#!/bin/bash
# run_order_brute.sh — full 8! x 6^8 ordering sweep for the 24 polynomial words.
# Phase 1: C checksum sweep (~20-30 min on 64 threads, ~12.7 GB survivors on disk)
# Phase 2: BIP84 derivation on survivors (~2 h on 64 workers)
# Any hit prints *** HIT *** and is saved to ORDER_HITS.txt. Exit 2 on hit.
set -e
cd /workspace
mkdir -p surv

echo "[1/3] compiling order_brute..."
gcc -O3 -march=native -fopenmp -o order_brute order_brute.c

echo "[2/3] checksum sweep over 40320 x 1679616 = 67,696,281,600 orderings..."
OMP_NUM_THREADS=${OMP_NUM_THREADS:-64} ./order_brute 2>&1 | grep -E "thread .* surv=" | tail -8 || true
echo "survivors on disk:"
ls -la surv/ | tail -5
du -sh surv/

echo "[3/3] deriving BIP84 addresses for survivors..."
python3 order_consume.py ${WORKERS:-64}
