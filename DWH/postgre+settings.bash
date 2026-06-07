#!/usr/bin/env bash
# ============================================================
# Install & configure PostgreSQL on Ubuntu (Raspberry Pi)
# - Installs PostgreSQL from PGDG repo
# - Binds to Tailscale IP
# - Allows Tailscale subnet 100.64.0.0/10 (SCRAM)
# - Creates DB 'masterdb' (idempotent)
# - Creates user 'root' with password 'groep14!' (idempotent)
# - Restarts the correct cluster service (e.g. postgresql@18-main)
# ============================================================

set -euo pipefail

DB_NAME="masterdb"
DB_USER="root"
DB_PASS="groep14!"
TAILSCALE_SUBNET="100.64.0.0/10"

echo "==> Updating package lists..."
sudo apt update -y

echo "==> Installing prerequisites..."
sudo apt install -y wget gnupg lsb-release ca-certificates

echo "==> Adding PostgreSQL PGDG apt repository..."
sudo mkdir -p /etc/apt/sources.list.d
echo "deb http://apt.postgresql.org/pub/repos/apt $(lsb_release -cs)-pgdg main" | \
  sudo tee /etc/apt/sources.list.d/pgdg.list >/dev/null

echo "==> Importing PGDG signing key..."
wget -qO- https://www.postgresql.org/media/keys/ACCC4CF8.asc | \
  sudo tee /etc/apt/trusted.gpg.d/postgres.asc >/dev/null

echo "==> Refreshing package lists (PGDG enabled)..."
sudo apt update -y

echo "==> Installing PostgreSQL server & contrib..."
sudo apt install -y postgresql postgresql-contrib

echo "==> Detecting active PostgreSQL cluster..."
# On Debian/Ubuntu, pg_lsclusters lists clusters; we pick the online one or the highest version main
if command -v pg_lsclusters >/dev/null 2>&1; then
  # Try to pick an online cluster first; else pick the highest version main
  CLUSTER_LINE="$(pg_lsclusters | awk 'NR>1 && $4=="online"{print $1, $2, $3; exit}')"
  if [[ -z "${CLUSTER_LINE}" ]]; then
    CLUSTER_LINE="$(pg_lsclusters | awk 'NR>1{print $1, $2, $3}' | sort -V | tail -n1)"
  fi
  read -r PG_VER PG_CLUSTER PG_PORT <<<"${CLUSTER_LINE}"
else
  # Fallback (common default)
  PG_VER="$(ls /etc/postgresql | sort -V | tail -n1)"
  PG_CLUSTER="main"
  PG_PORT="5432"
fi

: "${PG_VER:=18}"
: "${PG_CLUSTER:=main}"
: "${PG_PORT:=5432}"

echo "    -> Version: ${PG_VER}, Cluster: ${PG_CLUSTER}, Port: ${PG_PORT}"

CONF_DIR="/etc/postgresql/${PG_VER}/${PG_CLUSTER}"
CONF_FILE="${CONF_DIR}/postgresql.conf"
HBA_FILE="${CONF_DIR}/pg_hba.conf"
SERVICE="postgresql@${PG_VER}-${PG_CLUSTER}"

echo "==> Ensuring the cluster service is enabled and started..."
sudo systemctl enable "${SERVICE}" >/dev/null || true
sudo systemctl start  "${SERVICE}" || true

echo "==> Detecting Tailscale IPv4 address..."
if ! command -v tailscale >/dev/null 2>&1; then
  echo "ERROR: Tailscale CLI not found. Please install/login to Tailscale first."
  exit 1
fi
TS_IP="$(tailscale ip -4 | head -n1 | tr -d '[:space:]')"
if [[ -z "${TS_IP}" ]]; then
  echo "ERROR: Could not detect Tailscale IPv4. Is Tailscale up? (tailscale up)"
  exit 1
fi
echo "    -> Tailscale IP: ${TS_IP}"

echo "==> Configuring postgresql.conf (listen_addresses & port)..."
sudo sed -i \
  -e "s/^[#[:space:]]*listen_addresses.*/listen_addresses = '${TS_IP//\//\\/}'/" \
  -e "s/^[#[:space:]]*port.*/port = ${PG_PORT}/" \
  "${CONF_FILE}"

# If lines didn't exist, append them to be safe
grep -q "^listen_addresses" "${CONF_FILE}" || echo "listen_addresses = '${TS_IP}'" | sudo tee -a "${CONF_FILE}" >/dev/null
grep -q "^port[[:space:]]*=" "${CONF_FILE}"   || echo "port = ${PG_PORT}" | sudo tee -a "${CONF_FILE}" >/dev/null

echo "==> Ensuring SCRAM auth for Tailscale subnet in pg_hba.conf..."
TS_RULE="host    all    all    ${TAILSCALE_SUBNET}    scram-sha-256"
if ! grep -qE "^[[:space:]]*host[[:space:]]+all[[:space:]]+all[[:space:]]+${TAILSCALE_SUBNET//\./\\.}[[:space:]]+scram-sha-256" "${HBA_FILE}"; then
  echo "${TS_RULE}" | sudo tee -a "${HBA_FILE}" >/dev/null
fi

echo "==> Restarting cluster service to apply network/auth changes..."
sudo systemctl restart "${SERVICE}"

echo "==> Creating role '${DB_USER}' (if missing) with SCRAM password..."
sudo -u postgres psql -p "${PG_PORT}" -v ON_ERROR_STOP=1 -c \
"DO $$
BEGIN
   IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = '${DB_USER}') THEN
      CREATE ROLE ${DB_USER} WITH LOGIN PASSWORD '${DB_PASS}';
   ELSE
      -- Ensure password matches what we expect (re-set to be safe)
      ALTER ROLE ${DB_USER} WITH PASSWORD '${DB_PASS}';
   END IF;
END $$;"

echo "==> Creating database '${DB_NAME}' (if missing) with owner '${DB_USER}'..."
# Use \gexec trick to run CREATE DATABASE outside of a DO/transaction
sudo -u postgres psql -p "${PG_PORT}" <<SQL
SELECT 'CREATE DATABASE ${DB_NAME} OWNER ${DB_USER}'
WHERE NOT EXISTS (SELECT FROM pg_database WHERE datname='${DB_NAME}') \gexec
SQL

echo "==> Granting privileges on database '${DB_NAME}' to '${DB_USER}'..."
sudo -u postgres psql -p "${PG_PORT}" -d "${DB_NAME}" -v ON_ERROR_STOP=1 -c \
"GRANT ALL PRIVILEGES ON DATABASE ${DB_NAME} TO ${DB_USER};"

echo "==> Verifying server is listening on Tailscale interface..."
ss -tulnp | grep ":${PG_PORT}" || true

echo "==> Quick sanity checks..."
sudo -u postgres psql -p "${PG_PORT}" -c "SHOW listen_addresses;"
sudo -u postgres psql -p "${PG_PORT}" -c "SHOW port;"
sudo -u postgres psql -p "${PG_PORT}" -c "SELECT datname FROM pg_database WHERE datname='${DB_NAME}';"

cat <<EOT

============================================================
 PostgreSQL is configured!

 Connect from DBeaver using:
   Host:      ${TS_IP}    (Pi's Tailscale IP)
   Port:      ${PG_PORT}
   Database:  ${DB_NAME}
   User:      ${DB_USER}
   Password:  ${DB_PASS}

 Notes:
 - Access allowed from the whole Tailscale subnet (${TAILSCALE_SUBNET}) via SCRAM.
 - To tighten access, replace ${TAILSCALE_SUBNET} with your laptop's Tailscale IP/32 in ${HBA_FILE}
   and restart: sudo systemctl restart ${SERVICE}
============================================================
EOT

# Show PostgreSQL version at the very end
psql --version || true
