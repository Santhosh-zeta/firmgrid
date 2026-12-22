#!/usr/bin/env bash
# Runs the whole FirmGrid loop on one machine with a simulated board:
# a coordinator, a simulated node, and a project submitting the example job.
# Needs: pip install -e ".[dev]"
set -euo pipefail

here="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
work="$(mktemp -d)"
port="${FIRMGRID_DEMO_PORT:-8080}"
pids=()
cleanup() {
  for pid in "${pids[@]}"; do kill "$pid" 2>/dev/null || true; done
  rm -rf "$work"
}
trap cleanup EXIT

cd "$work"
project_token="$(firmgrid coordinator admin --db fg.db add-project demo | tail -n 1)"
node_token="$(firmgrid coordinator admin --db fg.db add-node demo-node | tail -n 1)"

firmgrid coordinator serve --db fg.db --artifacts artifacts --port "$port" > coordinator.log 2>&1 &
pids+=($!)
for _ in $(seq 1 50); do
  curl -fs "http://127.0.0.1:$port/healthz" > /dev/null 2>&1 && break
  sleep 0.2
done

sed "s|http://127.0.0.1:8080|http://127.0.0.1:$port|" "$here/examples/node.simulated.yaml" > node.yaml
FIRMGRID_NODE_TOKEN="$node_token" firmgrid node run --simulate --config node.yaml > node.log 2>&1 &
pids+=($!)

for name in bootloader partition-table app; do
  head -c 4096 /dev/urandom > "$name.bin"
done

FIRMGRID_TOKEN="$project_token" firmgrid job run "$here/examples/jobs/hello-esp32-s3.yaml" \
  --coordinator "http://127.0.0.1:$port" \
  --wait-timeout 60 \
  --artifact bootloader.bin=bootloader.bin \
  --artifact partition-table.bin=partition-table.bin \
  --artifact app.bin=app.bin
