#!/usr/bin/env bash
# start_code_server.sh — restart code-server serving the FishFlow repo
#
# Stops any running code-server instances (matched by process name, plus
# systemd user units if present) and starts a fresh one bound to all
# interfaces so the repo is reachable remotely. Logs to .tmp/code-server.log.
#
# Usage:
#   ./scripts/start_code_server.sh           # default: 0.0.0.0:8080
#   ./scripts/start_code_server.sh stop      # just stop, don't restart
#   ./scripts/start_code_server.sh status    # show current state
#
# Environment overrides:
#   CODE_SERVER_PORT=9000  ./scripts/start_code_server.sh
#   CODE_SERVER_BIND=127.0.0.1:8080  ./scripts/start_code_server.sh   # local-only
#
# Auth uses code-server's default config at ~/.config/code-server/config.yaml.
# First run usually generates one; the password is written there in plaintext.

set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PORT="${CODE_SERVER_PORT:-8443}"   # 8080 was taken on Nate's box by another service
BIND_ADDR="${CODE_SERVER_BIND:-0.0.0.0:$PORT}"
LOG_DIR="$REPO_ROOT/.tmp"
LOG_FILE="$LOG_DIR/code-server.log"

stop_code_server() {
    echo "Stopping any existing code-server instances..."

    # Stop systemd user unit if it exists (don't fail if it doesn't)
    if command -v systemctl &>/dev/null; then
        systemctl --user stop code-server.service 2>/dev/null || true
    fi

    # Process-level stop. Match the actual binary, not arbitrary "code-server"
    # strings that might appear in unrelated commands.
    if pgrep -f "/code-server" &>/dev/null || pgrep -x code-server &>/dev/null; then
        pkill -f "/code-server" 2>/dev/null || true
        pkill -x code-server 2>/dev/null || true
        sleep 2
        # Forceful kill if any survive
        if pgrep -f "/code-server" &>/dev/null || pgrep -x code-server &>/dev/null; then
            echo "  graceful kill failed, sending SIGKILL"
            pkill -9 -f "/code-server" 2>/dev/null || true
            pkill -9 -x code-server 2>/dev/null || true
            sleep 1
        fi
        echo "  stopped."
    else
        echo "  (no instances were running)"
    fi
}

show_status() {
    if pgrep -f "/code-server" &>/dev/null || pgrep -x code-server &>/dev/null; then
        echo "code-server: RUNNING"
        echo "Processes:"
        pgrep -af "/code-server\|^code-server" 2>/dev/null | sed 's/^/  /' || true
        if command -v ss &>/dev/null; then
            echo "Listening ports:"
            ss -tlnp 2>/dev/null | grep code-server | sed 's/^/  /' || echo "  (none found via ss)"
        fi
    else
        echo "code-server: NOT RUNNING"
    fi
}

case "${1:-start}" in
    stop)
        stop_code_server
        exit 0
        ;;
    status)
        show_status
        exit 0
        ;;
    start|"")
        ;;  # fall through
    *)
        echo "Unknown action: $1"
        echo "Usage: $0 [start|stop|status]"
        exit 1
        ;;
esac

# --- start path ---

if ! command -v code-server &>/dev/null; then
    echo "ERROR: code-server is not installed."
    echo "Install it via: curl -fsSL https://code-server.dev/install.sh | sh"
    exit 1
fi

stop_code_server

# Verify the port is free now
if command -v ss &>/dev/null; then
    if ss -tlnp 2>/dev/null | grep -qE ":(${PORT}) "; then
        echo "WARNING: Port $PORT is still in use after stopping known code-server processes."
        echo "         Something else may be holding it. Listing port owners:"
        ss -tlnp 2>/dev/null | grep -E ":(${PORT}) " | sed 's/^/  /'
        echo "         If this is intentional, override with CODE_SERVER_PORT=<other>."
        exit 1
    fi
fi

mkdir -p "$LOG_DIR"

echo "Starting code-server on $BIND_ADDR"
echo "  Repo root: $REPO_ROOT"
echo "  Log file:  $LOG_FILE"

# Detach so the script can return; nohup keeps it alive after SSH disconnects.
nohup code-server \
    --bind-addr "$BIND_ADDR" \
    --disable-telemetry \
    "$REPO_ROOT" \
    >> "$LOG_FILE" 2>&1 &

server_pid=$!
sleep 2

if ! kill -0 "$server_pid" 2>/dev/null; then
    echo ""
    echo "ERROR: code-server failed to start. Tail of log:"
    echo "------"
    tail -20 "$LOG_FILE" || true
    echo "------"
    exit 1
fi

echo ""
echo "code-server started (PID $server_pid)"
echo ""
echo "Access URLs:"
if command -v hostname &>/dev/null; then
    # Print all non-loopback IPv4 addresses so the user can pick the one
    # that's reachable from their network.
    while read -r ip; do
        echo "  http://$ip:$PORT"
    done < <(hostname -I 2>/dev/null | tr ' ' '\n' | grep -v '^$' || true)
fi
echo "  http://localhost:$PORT     (from this machine)"
echo ""
echo "Authentication: see ~/.config/code-server/config.yaml for the password"
echo ""
echo "  Stop:   $0 stop"
echo "  Status: $0 status"
echo "  Logs:   tail -f $LOG_FILE"
