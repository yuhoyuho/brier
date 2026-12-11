#!/usr/bin/env bash
# Build the public synthetic demo: migrate, then calendar → synthetic bars → ingest → labels →
# three-model walk-forward. Same inputs as `verify.sh full`, so the demo run is the verified one.
# Safe to repeat: an unchanged code/config/data state reuses the existing run.
set -euo pipefail
cd "$(dirname "$0")/.."

: "${DATABASE_URL:?DATABASE_URL is required}"
export DATASET="${DATASET:-synthetic}"
if [[ "$DATASET" != synthetic ]]; then
    echo "demo-batch builds the synthetic dataset only (DATASET=$DATASET)" >&2
    exit 2
fi

brier() { uv run --project backend --no-sync brier "$@"; }

(cd backend && uv run --no-sync alembic upgrade head)
brier calendar sync
brier synth generate --seed 42 --tickers 3 --from 2023-01-02 --to 2024-07-31
brier ingest --source synthetic --from 2023-01-02 --to 2024-07-31
brier labels build
brier backtest --config configs/validation/verify.yaml --as-of '2024-08-01T16:00:00+09:00'
