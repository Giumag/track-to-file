#!/bin/bash
set -u
ROOT="$(cd "$(dirname "$0")" && pwd)"
exec /bin/bash "$ROOT/START.command" --repair
