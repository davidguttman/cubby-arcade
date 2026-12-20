#!/bin/bash
# Runs inside the WPE rootfs. ROCKNIX owns Sway, input and PulseAudio/PipeWire.
set -euo pipefail
# Also cover sessions launched without the native chroot wrapper.
export PYTHONDONTWRITEBYTECODE=1
cd /opt/cubby
export XDG_RUNTIME_DIR=/run/host-runtime
export XDG_DATA_HOME=/var/lib/handheld/profile
export XDG_CACHE_HOME=/var/lib/handheld/cache
export HOME=/var/lib/handheld
export PULSE_SERVER=unix:/run/host-runtime/pulse/native
export COG_PLATFORM_NAME=gtk4
export COG_PLATFORM_GTK4_KIOSK=1
export GDK_BACKEND=wayland
export GSK_RENDERER=opengl
# App releases carry their own Cog launcher (rocknix/build-bundled-cog.sh).
# Its library and GTK4 module still come from the pinned runtime.
export PATH=/opt/cubby/runtime/native/rg353v:/opt/cubby-cog-gtk4-kiosk/bin:$PATH
server_pid=
checker_pid=
log_ready=
session_log() {
  local message="Cubby session: $*"
  printf '%s\n' "$message" >&2
  [[ -n $log_ready ]] || return 0
  { printf '%(%Y-%m-%dT%H:%M:%S%z)T %s\n' -1 "$message" >> "$HOME/session.log"; } 2>/dev/null || true
}
cleanup() {
  local status=$?
  trap - EXIT
  local pid
  for pid in "$checker_pid" "$server_pid"; do
    [[ -n "$pid" ]] || continue
    kill "$pid" 2>/dev/null || true
    wait "$pid" 2>/dev/null || true
  done
  session_log "exit status=$status"
  exit "$status"
}
trap cleanup EXIT
trap 'exit 143' TERM INT
# Prefer the compositor's exported socket; otherwise choose its first socket.
wayland_ready() {
  local socket
  if [[ -n ${WAYLAND_DISPLAY:-} ]]; then
    case "$WAYLAND_DISPLAY" in
      /*) socket=$WAYLAND_DISPLAY ;;
      *) socket=$XDG_RUNTIME_DIR/$WAYLAND_DISPLAY ;;
    esac
    [[ -S "$socket" ]]
    return
  fi
  for socket in "$XDG_RUNTIME_DIR"/wayland-*; do
    [[ -S "$socket" ]] || continue
    export WAYLAND_DISPLAY=${socket##*/}
    return 0
  done
  return 1
}
server_args=()
start_server() {
  python3 "${server_args[@]}" -m rocknix.server "$@" &
  server_pid=$!
}
network_ready() {
  [[ -f /run/cubby-network/ready && -S /run/cubby-network/socket ]]
}
if [[ ${CUBBY_IMPORT_GATE:-} == 1 ]]; then
  # Only imports may overlap the helper's factory reset. Skip HOME's user site;
  # the server also waits for the wrapper's approval before constructing State.
  server_args=(-s)
  # On a normal SP cold boot, overlap imports with compositor startup too.
  # Claim once on the host runtime tmpfs: a pre-paint failure never writes
  # cubby-ui-ready. Any mkdir failure keeps the original display probe path.
  if [[ ${1:-} == 'Anbernic RG34XX-SP' && -z ${WAYLAND_DISPLAY:-}
        && ! -e $XDG_RUNTIME_DIR/cubby-ui-ready && ! -v CUBBY_ENTRY_PROBE
        && -z ${CUBBY_TRIAL_ACTIVE:-} && -z ${CUBBY_UPDATE_TRIAL:-}
        && -z ${CUBBY_NETWORK_SIMULATION:-} ]] &&
      mkdir -- "$XDG_RUNTIME_DIR/cubby-sp-import-attempted" 2>/dev/null; then
    start_server --wait-for-wayland
  fi
  for ((n=0; n<50; n++)); do
    # Probe without exporting a display that could disappear during reset.
    if [[ -z $server_pid ]] && (wayland_ready); then start_server; fi
    network_ready && break
    [[ -z $server_pid ]] || kill -0 "$server_pid"
    sleep .1
  done
  if ! network_ready; then
    session_log 'Network helper readiness timed out'
    exit 1
  fi
fi
mkdir -p "$XDG_DATA_HOME" "$XDG_CACHE_HOME"
# Only this session's small event log is persisted; ordinary process output
# remains in the journal. Never let a full/read-only log volume block startup.
{ [ ! -f "$HOME/session.log" ] || mv -fT "$HOME/session.log" "$HOME/session.previous.log"; } 2>/dev/null || true
{ [ -d "$HOME/session.log" ] || : > "$HOME/session.log"; } 2>/dev/null || true
log_ready=1
session_log "waiting for Wayland display=${WAYLAND_DISPLAY:-auto}"
for ((n=0; n<300; n++)); do
  if wayland_ready; then break; fi
  sleep .1
done
if ! wayland_ready; then
  session_log 'Wayland readiness timed out after 30 seconds'
  exit 1
fi
session_log "Wayland ready display=$WAYLAND_DISPLAY"
if [[ -z $server_pid ]]; then start_server; fi
# One interpreter for all probes; connect directly without proxies or redirects.
# Bash can interrupt wait on TERM, unlike a foreground Python command.
python3 - "$server_pid" <<'CUBBY_HEALTH' &
import http.client, json, os, signal, sys, time

pid = int(sys.argv[1])

def check_server():
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        sys.exit('Cubby server exited before HTTP readiness')

# A socket timeout alone resets on each read, so also bound the whole wait.
signal.signal(signal.SIGALRM, lambda *_: sys.exit('HTTP readiness timed out after 30 seconds'))
signal.alarm(30)
while True:
    check_server()
    conn = http.client.HTTPConnection('127.0.0.1', 8080, timeout=1)
    try:
        conn.request('GET', '/health')
        with conn.getresponse() as response:
            if response.status == 200:
                # Don't accept a valid prefix of an oversized or truncated reply.
                body = response.read(1025)
                length = int(response.getheader('Content-Length', len(body)))
                data = json.loads(body) if len(body) == length <= 1024 else None
                # A previous server might still own the port while ours starts.
                if (isinstance(data, dict) and data.get('ready') is True
                        and type(data.get('pid')) is int and data['pid'] == pid):
                    break
    except (OSError, ValueError, RecursionError, http.client.HTTPException):
        pass
    finally:
        conn.close()
    time.sleep(.05)
check_server()
CUBBY_HEALTH
checker_pid=$!
checker_status=0
wait "$checker_pid" || checker_status=$?
checker_pid=
if (( checker_status != 0 )); then exit "$checker_status"; fi
session_log 'HTTP ready'
# Do not force software graphics or disable WebKit sandboxing. A failure returns
# to the ROCKNIX launcher through the outer bounded restart/fallback wrapper.
# This bundle uses WPE WebKit's 2.0 API, where sandboxing is always enabled;
# Cog's --enable-sandbox option exists only for the older 1.x API.
# Memory: the RG34XXSP has 1 GB and no swap. With WebKit's defaults the one web process kept every game it had shown
# (the back/forward page cache) and never shed its caches, grew past 450 MB in a session, and the device thrashed:
# 6 to 82 s freezes. No page cache, and a memory limit so WebKit's own pressure handler sheds caches and collects
# garbage before the system runs dry: gently from ~300 MB (0.45 of 660), hard from ~400 MB (0.6). Cog sets the gentle
# threshold before the hard one and WebKit refuses a gentle one at or above the hard one's default 0.5 (0.65.2's 0.75
# was refused, leaving the default 0.33 = 150 MB, under the hub's own ~230 MB, so it purged every 5 s). Measured on the RG34XXSP, all nine games back to
# back two hours into a session: lowest free memory 60-86 MB and 6-82 s freezes before; 132-249 MB and none after.
# The kill threshold stays at its default (never). A web process that goes away is restarted by Cog: the server ends
# one grown over a session when a game is left for the hub, and sends a crashed game's reload to the hub
# (rocknix/server.py, FreshWebProcess). Cog itself exiting still ends the session, as before.
cog --platform=gtk4 --gamepad=manette --webprocess-failure=restart \
  --enable-page-cache=false --web-mem-limit=660 --web-conservative-threshold=0.45 \
  --web-strict-threshold=0.6 --web-check-interval=5 http://127.0.0.1:8080/
