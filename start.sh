#!/usr/bin/env bash
# start.sh — prereq check, install missing deps, free stale ports, clean stale
# locks, and bring up the openJobsPredator stack (backend + worker + frontend).
#
# Modes:
#   ./start.sh               # hybrid: redis in docker, api/worker/web on host
#   ./start.sh --docker      # everything in docker compose
#   ./start.sh --stop        # stop any stack started by this script
#
# Runs on Linux, macOS, and Windows (Git Bash / WSL). On native Windows, run
# from Git Bash — PowerShell users can also do: bash ./start.sh

set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$REPO_ROOT"

# ---------------------------------------------------------------------------
# OS detection + helpers
# ---------------------------------------------------------------------------
case "$(uname -s)" in
  MINGW*|MSYS*|CYGWIN*) OS=windows ;;
  Darwin*)              OS=macos ;;
  Linux*)               OS=linux ;;
  *)                    OS=unknown ;;
esac

C_RESET='\033[0m'; C_INFO='\033[1;36m'; C_WARN='\033[1;33m'; C_ERR='\033[1;31m'; C_OK='\033[1;32m'
log()  { printf "${C_INFO}==>${C_RESET} %s\n" "$*"; }
ok()   { printf "${C_OK}  ok${C_RESET}  %s\n" "$*"; }
warn() { printf "${C_WARN}  !!${C_RESET}  %s\n" "$*"; }
err()  { printf "${C_ERR}  xx${C_RESET}  %s\n" "$*" >&2; }

# ---------------------------------------------------------------------------
# Args
# ---------------------------------------------------------------------------
MODE=hybrid
ACTION=start
for arg in "$@"; do
  case "$arg" in
    --docker)  MODE=docker ;;
    --hybrid)  MODE=hybrid ;;
    --stop)    ACTION=stop ;;
    -h|--help)
      sed -n '2,12p' "$0" | sed 's/^# //; s/^#//'
      exit 0 ;;
    *) err "unknown arg: $arg"; exit 2 ;;
  esac
done

# ---------------------------------------------------------------------------
# Port / process release
# ---------------------------------------------------------------------------
free_port() {
  local port="$1"
  local killed=0
  if [[ "$OS" == "windows" ]]; then
    # netstat output: Proto Local Foreign State PID
    local pids
    pids=$(netstat -ano 2>/dev/null \
      | awk -v p=":$port\$" '$2 ~ p && $4=="LISTENING" {print $5}' \
      | sort -u || true)
    for pid in $pids; do
      if [ -n "$pid" ] && taskkill //F //PID "$pid" //T >/dev/null 2>&1; then
        warn "killed pid $pid holding :$port"
        killed=$((killed + 1))
      fi
    done
  else
    # -sTCP:LISTEN restricts to listeners — won't blow away unrelated processes
    # that merely have an outbound connection to this port.
    local pids
    pids=$(lsof -ti tcp:"$port" -sTCP:LISTEN 2>/dev/null || true)
    for pid in $pids; do
      if [ -n "$pid" ] && kill -9 "$pid" 2>/dev/null; then
        warn "killed pid $pid holding :$port"
        killed=$((killed + 1))
      fi
    done
  fi
  # Brief settle so the OS releases the socket before the next bind().
  [ "$killed" -gt 0 ] && sleep 1
  return 0
}

stop_pidfile() {
  [ -f .pids ] || return 0
  while IFS='=' read -r name pid; do
    [ -n "${pid:-}" ] || continue
    if [[ "$OS" == "windows" ]]; then
      taskkill //F //PID "$pid" //T >/dev/null 2>&1 || true
    else
      kill -TERM "$pid" 2>/dev/null || true
      sleep 1
      kill -KILL "$pid" 2>/dev/null || true
    fi
  done < .pids
  rm -f .pids
}

# ---------------------------------------------------------------------------
# --stop path
# ---------------------------------------------------------------------------
if [[ "$ACTION" == "stop" ]]; then
  log "Stopping host processes (from .pids)"
  stop_pidfile
  log "Freeing ports 18000, 15173"
  free_port 18000
  free_port 15173
  log "Stopping docker compose stack"
  docker compose down --remove-orphans 2>/dev/null || true
  ok "Stopped."
  exit 0
fi

# ---------------------------------------------------------------------------
# Prerequisite check
# ---------------------------------------------------------------------------
log "Checking prerequisites"

PY=""
for cand in python python3 py; do
  if command -v "$cand" >/dev/null 2>&1; then PY="$cand"; break; fi
done
[ -n "$PY" ] || { err "python 3.11+ not found in PATH"; exit 1; }

PY_VER=$("$PY" -c 'import sys;print("%d.%d"%sys.version_info[:2])')
PY_MAJOR=${PY_VER%.*}; PY_MINOR=${PY_VER#*.}
if [ "$PY_MAJOR" -lt 3 ] || { [ "$PY_MAJOR" -eq 3 ] && [ "$PY_MINOR" -lt 11 ]; }; then
  err "python $PY_VER found; need >=3.11"; exit 1
fi
ok "python $PY_VER ($PY)"

command -v node >/dev/null 2>&1 || { err "node not found (need >=18)"; exit 1; }
NODE_VER=$(node -v | sed 's/^v//')
ok "node $NODE_VER"

command -v npm >/dev/null 2>&1 || { err "npm not found"; exit 1; }
ok "npm $(npm -v)"

command -v docker >/dev/null 2>&1 || { err "docker not found (needed for redis)"; exit 1; }
docker info >/dev/null 2>&1 || { err "docker daemon not running"; exit 1; }
ok "docker $(docker --version | awk '{print $3}' | tr -d ,)"

# ---------------------------------------------------------------------------
# .env bootstrap (copy template, fill MASTER_KEK if blank)
# ---------------------------------------------------------------------------
if [ ! -f .env ]; then
  cp .env.example .env
  log "Created .env from .env.example"
fi

if ! grep -E '^MASTER_KEK_BASE64=.+' .env >/dev/null 2>&1; then
  KEK=$("$PY" -c 'import base64,os;print(base64.b64encode(os.urandom(32)).decode())')
  if grep -E '^MASTER_KEK_BASE64=' .env >/dev/null 2>&1; then
    if [[ "$OS" == "macos" ]]; then
      sed -i '' "s|^MASTER_KEK_BASE64=.*|MASTER_KEK_BASE64=$KEK|" .env
    else
      sed -i "s|^MASTER_KEK_BASE64=.*|MASTER_KEK_BASE64=$KEK|" .env
    fi
  else
    printf '\nMASTER_KEK_BASE64=%s\n' "$KEK" >> .env
  fi
  ok "Generated MASTER_KEK_BASE64"
fi

# ---------------------------------------------------------------------------
# Python venv + deps
# ---------------------------------------------------------------------------
if [ ! -d .venv ]; then
  log "Creating .venv"
  "$PY" -m venv .venv
fi
if [[ "$OS" == "windows" ]]; then
  # shellcheck disable=SC1091
  source .venv/Scripts/activate
else
  # shellcheck disable=SC1091
  source .venv/bin/activate
fi

# Only reinstall if pyproject.toml is newer than the venv marker
VENV_STAMP=".venv/.deps-installed"
if [ ! -f "$VENV_STAMP" ] || [ pyproject.toml -nt "$VENV_STAMP" ]; then
  log "Installing Python deps (pip install -e .[dev])"
  # NB: must use `python -m pip` to upgrade pip on Windows — pip.exe can't
  # overwrite itself while running. Native pip download bars are shown
  # (no --quiet); --progress-bar on forces them even when TTY detection fails.
  python -m pip install --upgrade --progress-bar on pip
  python -m pip install --progress-bar on -e ".[dev]"
  touch "$VENV_STAMP"
else
  ok "Python deps up to date"
fi

# Playwright chromium — only install if browser is missing
if ! python -c "from playwright.sync_api import sync_playwright" >/dev/null 2>&1; then
  err "playwright not importable after pip install"; exit 1
fi
PW_STAMP=".venv/.playwright-installed"
if [ ! -f "$PW_STAMP" ]; then
  log "Installing Playwright chromium"
  python -m playwright install chromium
  touch "$PW_STAMP"
else
  ok "Playwright chromium present"
fi

# ---------------------------------------------------------------------------
# Frontend deps
# ---------------------------------------------------------------------------
if [ ! -d apps/web/node_modules ] || [ apps/web/package.json -nt apps/web/node_modules ]; then
  log "Installing web deps (npm install)"
  # Show native npm progress; suppress only fund/audit chatter.
  (cd apps/web && npm install --no-fund --no-audit --progress=true)
else
  ok "Web deps up to date"
fi

# ---------------------------------------------------------------------------
# Stop any prior stack and free ports
# ---------------------------------------------------------------------------
log "Stopping any prior stack"
stop_pidfile
docker compose down --remove-orphans >/dev/null 2>&1 || true

log "Releasing ports 18000 (api) and 15173 (web)"
free_port 18000
free_port 15173

# Stale SQLite locks: the only durable lock is the OS-level file lock held by
# a live process — killing holders above releases it. WAL/SHM files are NOT
# locks and contain committed-but-uncheckpointed data; do not delete them.
# We do clean orphaned advisory lock files written by app code (if any).
if [ -d data ]; then
  STALE=$(find data -type f \( -name '*.lock' -o -name '*.pid' \) 2>/dev/null || true)
  if [ -n "$STALE" ]; then
    log "Removing stale lock/pid files under data/"
    echo "$STALE" | xargs rm -f
  fi
fi

mkdir -p data/sqlite data/attachments logs

# ---------------------------------------------------------------------------
# Mode: full docker
# ---------------------------------------------------------------------------
if [[ "$MODE" == "docker" ]]; then
  log "Building & starting full docker compose stack"
  docker compose up -d --build
  log "Waiting for API health"
  for _ in $(seq 1 60); do
    if curl -fsS http://localhost:18000/health >/dev/null 2>&1; then break; fi
    sleep 1
  done
  ok "API:  http://localhost:18000/docs"
  ok "Web:  http://localhost:15173"
  ok "Login: admin / admin123"
  echo
  log "Tailing compose logs (Ctrl-C detaches; containers keep running)"
  exec docker compose logs -f
fi

# ---------------------------------------------------------------------------
# Mode: hybrid — redis in docker, rest on host
# ---------------------------------------------------------------------------
log "Starting redis (docker)"
docker compose up -d redis

log "Waiting for redis"
for _ in $(seq 1 30); do
  if docker compose exec -T redis redis-cli ping 2>/dev/null | grep -q PONG; then
    ok "redis ready"; break
  fi
  sleep 1
done

# ---------------------------------------------------------------------------
# DB migrations + seeds (idempotent)
# ---------------------------------------------------------------------------
log "Running migrations (alembic upgrade head)"
alembic upgrade head

log "Seeding admin / sites / LLM configs (idempotent — errors here are non-fatal)"
python scripts/bootstrap_admin.py    || warn "bootstrap_admin reported errors (probably already seeded)"
python scripts/seed_sites.py         || warn "seed_sites reported errors (probably already seeded)"
python scripts/seed_llm_configs.py   || warn "seed_llm_configs reported errors (probably already seeded)"

# ---------------------------------------------------------------------------
# Launch backend, worker, frontend
# ---------------------------------------------------------------------------
# Celery on Windows needs --pool=solo (prefork doesn't fork on Win32).
CELERY_POOL_FLAG=""
if [[ "$OS" == "windows" ]]; then CELERY_POOL_FLAG="--pool=solo"; fi

log "Starting API on :18000"
free_port 18000   # belt-and-suspenders: anything that grabbed :18000 since the earlier sweep dies now
uvicorn apps.api.main:app --host 0.0.0.0 --port 18000 --reload \
  >logs/api.log 2>&1 &
API_PID=$!

log "Starting Celery worker (queues: default,scrape,cv,apply,imports)"
# 'imports' is included for backwards-compat — some older API code paths
# enqueued profile-import jobs to that queue name. Harmless if empty.
celery -A apps.worker.celery_app worker -l info \
  -Q default,scrape,cv,apply,imports $CELERY_POOL_FLAG \
  >logs/worker.log 2>&1 &
WORKER_PID=$!

log "Starting web on :15173"
free_port 15173   # belt-and-suspenders
( cd apps/web && npm run dev -- --host 0.0.0.0 >../../logs/web.log 2>&1 ) &
WEB_PID=$!

cat >.pids <<EOF
api=$API_PID
worker=$WORKER_PID
web=$WEB_PID
EOF

cleanup() {
  echo
  log "Shutting down (kill API=$API_PID worker=$WORKER_PID web=$WEB_PID)"
  if [[ "$OS" == "windows" ]]; then
    taskkill //F //T //PID "$API_PID" //PID "$WORKER_PID" //PID "$WEB_PID" >/dev/null 2>&1 || true
  else
    kill -TERM "$API_PID" "$WORKER_PID" "$WEB_PID" 2>/dev/null || true
    sleep 1
    kill -KILL "$API_PID" "$WORKER_PID" "$WEB_PID" 2>/dev/null || true
  fi
  rm -f .pids
}
trap cleanup INT TERM EXIT

log "Waiting for API /health"
HEALTHY=0
for _ in $(seq 1 60); do
  if curl -fsS http://localhost:18000/health >/dev/null 2>&1; then HEALTHY=1; break; fi
  sleep 1
done
if [ "$HEALTHY" -eq 1 ]; then ok "API ready"; else warn "API did not pass health check in 60s — see logs/api.log"; fi

echo
echo "  API:    http://localhost:18000/docs   (pid $API_PID, log: logs/api.log)"
echo "  Worker: queues default,scrape,cv,apply (pid $WORKER_PID, log: logs/worker.log)"
echo "  Web:    http://localhost:15173        (pid $WEB_PID, log: logs/web.log)"
echo "  Login:  admin / admin123  (forced password reset on first login)"
echo
echo "  Stop:   ./start.sh --stop      (or just Ctrl-C this terminal)"
echo

# Block until any child exits or user interrupts.
wait -n "$API_PID" "$WORKER_PID" "$WEB_PID" 2>/dev/null || true
warn "A child process exited — see logs/. Other services still running."
wait
