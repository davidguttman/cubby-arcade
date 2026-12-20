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
use_wl_cog=0
if [[ ${1:-} == 'Anbernic RG34XX-SP' && -f /opt/cubby/runtime/native/rg353v/cog-wl/libcogplatform-wl.so ]]; then
  use_wl_cog=1
  export COG_PLATFORM_NAME=wl
  export COG_MODULEDIR=/opt/cubby/runtime/native/rg353v/cog-wl
  export COG_PLATFORM_WL_VIEW_FULLSCREEN=1
  export COG_PLATFORM_WL_VIEW_WIDTH=720
  export COG_PLATFORM_WL_VIEW_HEIGHT=480
fi
# App releases carry their own Cog launcher (rocknix/build-bundled-cog.sh).
# Its library and GTK4 module still come from the pinned runtime.
export PATH=/opt/cubby/runtime/native/rg353v:/opt/cubby-cog-gtk4-kiosk/bin:$PATH
server_pid=
checker_pid=
cog_pid=
sp_early_server=0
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
  for pid in "$cog_pid" "$checker_pid" "$server_pid"; do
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
    sp_early_server=1
    rm -f "$XDG_RUNTIME_DIR/cubby-http-bound-failed" 2>/dev/null || true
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
start_probe() {
  # One interpreter for all probes; connect directly without proxies or redirects.
  # Bash can interrupt wait on TERM, unlike a foreground Python command.
  python3 - "$server_pid" "$sp_early_server" "$XDG_RUNTIME_DIR" <<'CUBBY_HEALTH' &
import glob, http.client, json, os, signal, stat, sys, time

pid = int(sys.argv[1])
wait_wl = sys.argv[2] == '1'
runtime_dir = sys.argv[3]

def check_server():
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        sys.exit('Cubby server exited before HTTP readiness')

if wait_wl and not os.environ.get('WAYLAND_DISPLAY'):
    wl_deadline = time.monotonic() + 31
    while time.monotonic() < wl_deadline:
        check_server()
        try:
            if any(stat.S_ISSOCK(os.lstat(p).st_mode) for p in glob.glob(os.path.join(runtime_dir, 'wayland-*'))):
                break
        except OSError:
            pass
        time.sleep(.02)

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
    time.sleep(.015)
check_server()
CUBBY_HEALTH
  checker_pid=$!
}
if [[ -n $server_pid ]]; then
  start_probe
fi
log_ready=1
session_log "waiting for Wayland display=${WAYLAND_DISPLAY:-auto}"
for ((n=0; n<300; n++)); do
  if wayland_ready; then break; fi
  if (( n < 20 && sp_early_server == 1 )); then
    sleep .03; if wayland_ready; then break; fi
    sleep .03; if wayland_ready; then break; fi
    sleep .04
  else
    sleep .1
  fi
done
if ! wayland_ready; then
  session_log 'Wayland readiness timed out after 30 seconds'
  exit 1
fi
session_log "Wayland ready display=$WAYLAND_DISPLAY"
if [[ -S "$XDG_RUNTIME_DIR/bus" ]]; then
  export DBUS_SESSION_BUS_ADDRESS="unix:path=$XDG_RUNTIME_DIR/bus"
fi
cog_args=(
  --gamepad=manette --webprocess-failure=restart
  --enable-page-cache=false --web-mem-limit=660 --web-conservative-threshold=0.45
  --web-strict-threshold=0.6 --web-check-interval=5 http://127.0.0.1:8080/
)
if [[ -z $server_pid ]]; then start_server; fi
if [[ -z $checker_pid ]]; then start_probe; fi
if [[ $sp_early_server == 1 && $use_wl_cog == 1 && ! -e $XDG_RUNTIME_DIR/cubby-http-bound-failed ]] && kill -0 "$server_pid" 2>/dev/null; then
  LD_LIBRARY_PATH= cog --platform=wl "${cog_args[@]}" &
  cog_pid=$!
fi
checker_status=0
wait "$checker_pid" || checker_status=$?
checker_pid=
if (( checker_status != 0 )); then exit "$checker_status"; fi
kill -0 "$server_pid"
session_log 'HTTP ready'
if [[ -n $cog_pid ]]; then
  cog_status=0
  wait "$cog_pid" || cog_status=$?
  cog_pid=
  exit "$cog_status"
fi
if [[ $use_wl_cog == 1 ]]; then
  LD_LIBRARY_PATH= cog --platform=wl "${cog_args[@]}"
else
  cog --platform=gtk4 "${cog_args[@]}"
fi
