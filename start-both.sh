#!/bin/bash
# Runs the website and the collector in one container, for hosts where only
# one machine can use the database's disk. Locally, compose.yaml runs them
# as two containers instead.

python -m floodmap.scheduler &
collector=$!
gunicorn "floodmap.web.app:create_app()" &
website=$!

stopping=false
stop_both() {
  kill -TERM "$collector" "$website" 2>/dev/null
}
trap 'stopping=true; stop_both' TERM INT

# Continues when either one exits, or when the host asks us to stop.
wait -n
stop_both
# Let both finish what they are doing.
wait "$collector"
wait "$website"

if [ "$stopping" = true ]; then
  exit 0
fi
echo "The website or collector stopped unexpectedly" >&2
exit 1
