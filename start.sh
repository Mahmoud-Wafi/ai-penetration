#!/bin/bash
# ============================================================
#  PentaScanner AI — Start Everything Without Docker
# ============================================================

PROJECT_DIR="$(cd "$(dirname "$0")" && pwd)"
BACKEND_DIR="$PROJECT_DIR/backend"
ZAP_DIR="$PROJECT_DIR/ZAP_2.16.1"
ZAP_PORT=8080
DJANGO_PORT=5000

GREEN='\033[0;32m'
YELLOW='\033[1;33m'
RED='\033[0;31m'
NC='\033[0m'

echo -e "${GREEN}========================================${NC}"
echo -e "${GREEN}   PentaScanner AI — Starting Services  ${NC}"
echo -e "${GREEN}========================================${NC}"

# ---- Helper: find Java 17+ ----
find_java17() {
  # Check if JAVA_HOME is already set and valid
  if [ -n "$JAVA_HOME" ]; then
    local ver
    ver=$("$JAVA_HOME/bin/java" -version 2>&1 | awk -F '"' '/version/ {print $2}' | cut -d'.' -f1)
    [ "$ver" -ge 17 ] 2>/dev/null && echo "$JAVA_HOME/bin/java" && return
  fi
  # Search common install paths
  for candidate in \
    /usr/lib/jvm/java-17-openjdk-amd64/bin/java \
    /usr/lib/jvm/java-17-openjdk/bin/java \
    /usr/lib/jvm/java-21-openjdk-amd64/bin/java \
    /usr/local/lib/jvm/java-17/bin/java; do
    if [ -x "$candidate" ]; then
      echo "$candidate"
      return
    fi
  done
  # Fallback: use whatever update-alternatives says
  update-alternatives --list java 2>/dev/null | while read -r j; do
    local ver
    ver=$("$j" -version 2>&1 | awk -F '"' '/version/ {print $2}' | cut -d'.' -f1)
    [ "$ver" -ge 17 ] 2>/dev/null && echo "$j" && return
  done
}

JAVA17=$(find_java17)

if [ -z "$JAVA17" ]; then
  echo -e "${RED}[ERROR] Java 17+ is required for ZAP but was not found.${NC}"
  echo "        Install it with:  sudo apt install openjdk-17-jre"
  exit 1
fi
echo -e "${GREEN}[✓] Java 17+ found: $JAVA17${NC}"
echo -e "    $($JAVA17 -version 2>&1 | head -1)"

# ---- Check ZAP ----
if [ ! -f "$ZAP_DIR/zap.sh" ]; then
  if [ -f "$PROJECT_DIR/ZAP_Linux.tar.gz" ]; then
    echo -e "${YELLOW}[→] Extracting ZAP_Linux.tar.gz ...${NC}"
    tar -xzf "$PROJECT_DIR/ZAP_Linux.tar.gz" -C "$PROJECT_DIR"
    chmod +x "$ZAP_DIR/zap.sh"
  else
    echo -e "${RED}[ERROR] ZAP not found. Please place ZAP_Linux.tar.gz in the project root.${NC}"
    exit 1
  fi
fi
chmod +x "$ZAP_DIR/zap.sh"

# ---- Kill any leftover processes on our ports ----
echo -e "\n${YELLOW}[→] Freeing ports $ZAP_PORT and $DJANGO_PORT if in use ...${NC}"
fuser -k ${ZAP_PORT}/tcp 2>/dev/null || true
fuser -k ${DJANGO_PORT}/tcp 2>/dev/null || true
sleep 1

# ---- 1. Start ZAP in daemon mode using Java 17 ----
echo -e "\n${YELLOW}[1/3] Starting OWASP ZAP daemon on port $ZAP_PORT ...${NC}"

export JAVA_HOME
JAVA_HOME="$(dirname "$(dirname "$JAVA17")")"

"$ZAP_DIR/zap.sh" \
  -daemon \
  -host 127.0.0.1 \
  -port "$ZAP_PORT" \
  -config api.disablekey=true \
  -config api.addrs.addr.name=.* \
  -config api.addrs.addr.regex=true \
  -nostdout \
  &
ZAP_PID=$!
echo "    ZAP PID: $ZAP_PID"

# Wait for ZAP API to be ready (up to 90 seconds)
echo -n "    Waiting for ZAP to start"
ZAP_READY=false
for i in $(seq 1 90); do
  if curl -s --max-time 2 "http://127.0.0.1:$ZAP_PORT/JSON/core/view/version/" &>/dev/null; then
    ZAP_READY=true
    echo -e " ${GREEN}✓${NC}"
    break
  fi
  echo -n "."
  sleep 1
done

if [ "$ZAP_READY" = false ]; then
  echo -e " ${RED}✗ (ZAP did not start in time - scans will use simulation mode)${NC}"
fi

# ---- 2. Activate venv + run Django ----
echo -e "\n${YELLOW}[2/3] Starting Django backend on port $DJANGO_PORT ...${NC}"
cd "$BACKEND_DIR"

if [ -f ".venv/bin/activate" ]; then
  source .venv/bin/activate
  echo "    Using virtualenv: $VIRTUAL_ENV"
else
  echo -e "${YELLOW}    Warning: No .venv found, using system Python${NC}"
fi

# Apply pending migrations (SQLite, no Postgres needed)
python manage.py migrate --run-syncdb 2>/dev/null || true

# Set env vars for local run
export ZAP_API_URL="http://127.0.0.1:$ZAP_PORT"
export ZAP_API_KEY=""
export DEBUG=True

python manage.py runserver 0.0.0.0:$DJANGO_PORT &
DJANGO_PID=$!
echo "    Django PID: $DJANGO_PID"

# Wait for Django to respond
echo -n "    Waiting for Django to start"
for i in $(seq 1 20); do
  if curl -s --max-time 1 "http://127.0.0.1:$DJANGO_PORT/" &>/dev/null; then
    echo -e " ${GREEN}✓${NC}"
    break
  fi
  echo -n "."
  sleep 1
done
echo ""

echo -e "${GREEN}========================================${NC}"
echo -e "${GREEN}   ✅  All services running!            ${NC}"
echo -e "${GREEN}========================================${NC}"
echo ""
echo -e "  🌐 Frontend  → file://$PROJECT_DIR/index.html"
echo -e "  ⚙️  Backend   → http://127.0.0.1:$DJANGO_PORT"
echo -e "  🔍 ZAP API   → http://127.0.0.1:$ZAP_PORT"
echo ""
echo -e "  ZAP ready:  $([ "$ZAP_READY" = true ] && echo '✅ YES — real scans enabled' || echo '⚠️  NO — simulation mode active')"
echo ""
echo -e "${YELLOW}Press Ctrl+C to stop all services.${NC}"

# Trap Ctrl+C and kill all background processes cleanly
cleanup() {
  echo -e "\n${RED}[→] Stopping all services...${NC}"
  kill $ZAP_PID 2>/dev/null || true
  kill $DJANGO_PID 2>/dev/null || true
  fuser -k ${ZAP_PORT}/tcp 2>/dev/null || true
  fuser -k ${DJANGO_PORT}/tcp 2>/dev/null || true
  echo -e "${GREEN}Done. Goodbye!${NC}"
  exit 0
}
trap cleanup INT TERM

# Keep al