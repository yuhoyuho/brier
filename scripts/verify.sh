#!/usr/bin/env bash
set -euo pipefail

if [[ $# -ne 1 || ( "$1" != quick && "$1" != full ) ]]; then
    printf 'Usage: %s {quick|full}\n' "$0" >&2
    exit 2
fi

mode=$1
root=$(cd "$(dirname "$0")/.." && pwd)
cd "$root"
mkdir -p artifacts/verify
log_dir=$(mktemp -d "$root/artifacts/verify/$mode.XXXXXX")
printf 'Verification logs: %s\n' "$log_dir"

run_step() {
    local name=$1
    shift
    local log="$log_dir/$name.log"
    local status setting value
    printf '\n[%s] running\n' "$name"
    printf 'Command:'
    printf ' %q' "$@"
    printf '\n'
    if "$@" >"$log" 2>&1; then
        cat "$log"
        printf '[%s] passed\n' "$name"
    else
        status=$?
        cat "$log" >&2
        printf '[%s] failed (exit %s)\n' "$name" "$status" >&2
        printf 'Reproduce: cd %q &&' "$root" >&2
        for setting in CI BRIER_REQUIRE_COMPARISON BRIER_VERIFY_API_PORT BRIER_VERIFY_WEB_PORT; do
            value=${!setting-}
            if [[ -n $value ]]; then
                printf ' %s=%q' "$setting" "$value" >&2
            fi
        done
        printf ' ./scripts/verify.sh %s\nLog: %s\n' "$mode" "$log" >&2
        exit "$status"
    fi
}

run_in() (
    cd "$1" || exit
    shift
    "$@"
)

preflight() {
    local file tool missing=0
    local files=(backend/pyproject.toml backend/uv.lock frontend/package.json frontend/package-lock.json)
    local commands=(uv npm)

    if [[ $mode == full ]]; then
        files+=(backend/alembic.ini configs/validation/verify.yaml frontend/playwright.config.ts)
        commands+=(docker)
    fi

    for file in "${files[@]}"; do
        if [[ ! -f $file ]]; then
            printf 'Missing project input: %s\n' "$file" >&2
            missing=1
        fi
    done
    for tool in "${commands[@]}"; do
        if ! command -v "$tool" >/dev/null; then
            printf 'Missing executable: %s\n' "$tool" >&2
            missing=1
        fi
    done
    if (( missing )); then
        printf 'Bootstrap and environment requirements: docs/tasks.md\n' >&2
    fi
    return "$missing"
}

check_profile() {
    profile=$(cat scripts/verify-profile) || return
    case "$profile" in
        baseline|comparison) printf 'Profile: %s\n' "$profile" ;;
        *) printf 'Set scripts/verify-profile to baseline or comparison.\n' >&2; return 2 ;;
    esac
    if [[ ${BRIER_REQUIRE_COMPARISON:-0} == 1 && $profile != comparison ]]; then
        printf 'This check requires the comparison profile.\n' >&2
        return 2
    fi
}

cleanup() {
    if [[ -s $log_dir/postgres.cid ]]; then
        local container
        container=$(cat "$log_dir/postgres.cid")
        docker logs "$container" > "$log_dir/postgres.log" 2>&1 || true
        if ! docker rm -f -v "$container" > "$log_dir/postgres-remove.log" 2>&1; then
            printf 'PostgreSQL cleanup failed. Reproduce: docker rm -f -v %q\nLog: %s\n' \
                "$container" "$log_dir/postgres-remove.log" >&2
            return 1
        fi
    fi
}

wait_for_postgres() {
    local attempt
    for ((attempt = 1; attempt <= 60; attempt++)); do
        if docker exec "$postgres_id" pg_isready -q -h 127.0.0.1 -U verify -d brier_verify; then
            return 0
        fi
        sleep 1
    done
    printf 'PostgreSQL did not accept connections within 60 seconds.\n' >&2
    return 1
}

configure_database() {
    local address port
    address=$(docker port "$postgres_id" 5432/tcp) || return
    port=${address#127.0.0.1:}
    if [[ $address != 127.0.0.1:* || ! $port =~ ^[0-9]+$ ]]; then
        printf 'Unexpected PostgreSQL port mapping: %s\n' "$address" >&2
        return 1
    fi
    printf '%s\n' "$port" > "$log_dir/postgres.port"
}

snapshot() {
    docker exec -i "$postgres_id" psql -XqAt -F $'\t' -v ON_ERROR_STOP=1 -U verify -d brier_verify \
        < scripts/verify-replay.sql > "$1"
}

run_step profile check_profile
run_step prerequisites preflight

unit_marker="not postgres"
api_marker="postgres"
playwright_args=(test)
if [[ $profile == baseline ]]; then
    unit_marker+=" and not comparison"
    api_marker+=" and not comparison"
    playwright_args+=(--grep-invert '@comparison')
fi

run_step backend-dependencies run_in backend uv sync --locked
run_step pytest run_in backend uv run --no-sync pytest -m "$unit_marker"
run_step frontend-dependencies npm ci --prefix frontend
run_step typecheck npm --prefix frontend run typecheck
run_step vitest npm --prefix frontend run test:unit

if [[ $mode == full ]]; then
    trap cleanup EXIT
    trap 'exit 130' INT
    trap 'exit 143' TERM
    run_step docker docker info --format '{{.ServerVersion}}'
    run_step postgres-start docker run --detach --cidfile "$log_dir/postgres.cid" \
        -e POSTGRES_USER=verify -e POSTGRES_PASSWORD=verify -e POSTGRES_DB=brier_verify \
        -p 127.0.0.1::5432 postgres:16-alpine
    postgres_id=$(cat "$log_dir/postgres.cid")
    run_step postgres-ready wait_for_postgres
    run_step postgres-port configure_database

    export DATABASE_URL="postgresql+psycopg://verify:verify@127.0.0.1:$(cat "$log_dir/postgres.port")/brier_verify"
    export DATASET=synthetic PUBLIC_DEMO=0 FSC_API_KEY=
    export BRIER_VERIFY_PROFILE="$profile" BRIER_VERIFY_LOG_DIR="$log_dir"
    export BRIER_DATA_DIR="$log_dir/data" BRIER_ARTIFACT_DIR="$log_dir/batch-artifacts"

    run_step migrate run_in backend uv run --no-sync alembic upgrade head
    for pass in 1 2; do
        run_step "calendar-$pass" uv run --project backend --no-sync brier calendar sync
        run_step "generate-$pass" uv run --project backend --no-sync brier synth generate \
            --seed 42 --tickers 3 --from 2023-01-02 --to 2024-07-31
        run_step "ingest-$pass" uv run --project backend --no-sync brier ingest \
            --source synthetic --from 2023-01-02 --to 2024-07-31
        run_step "labels-$pass" uv run --project backend --no-sync brier labels build
        run_step "backtest-$pass" uv run --project backend --no-sync brier backtest \
            --config configs/validation/verify.yaml --as-of '2024-08-01T16:00:00+09:00'
        run_step "snapshot-$pass" snapshot "$log_dir/replay-$pass.tsv"
    done
    run_step replay diff -u "$log_dir/replay-1.tsv" "$log_dir/replay-2.tsv"
    BRIER_VERIFY_BATCH_RUN_ID=$(awk -F '\t' '$1 == "run" {print $2}' "$log_dir/replay-1.tsv")
    export BRIER_VERIFY_BATCH_RUN_ID
    run_step api-contract run_in backend uv run --no-sync pytest -m "$api_marker"

    browser_args=(install chromium)
    if [[ ${CI:-} == true && $(uname -s) == Linux ]]; then
        browser_args=(install --with-deps chromium)
    fi
    run_step chromium run_in frontend npm exec --no -- playwright "${browser_args[@]}"
    run_step playwright run_in frontend npm exec --no -- playwright "${playwright_args[@]}"
    run_step postgres-cleanup cleanup
    trap - EXIT INT TERM
fi

printf '\nVerification passed. Mode: %s. Profile: %s. Logs: %s\n' "$mode" "$profile" "$log_dir"
