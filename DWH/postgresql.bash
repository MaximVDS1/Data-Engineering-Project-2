#!/usr/bin/env bash
# ============================================================
# Bash script to install PostgreSQL on Ubuntu
# - Installs PostgreSQL
# - Creates database 'masterdb'
# - Creates user 'root' with password 'groep14!'
# ============================================================

set -e  # exit immediately if a command fails

# Update package lists
echo "Updating package lists..."
sudo apt update -y

# Install required dependencies
echo "Installing prerequisites..."
sudo apt install -y wget gnupg lsb-release

# Add PostgreSQL repository (official)
echo "Adding PostgreSQL repository..."
sudo sh -c 'echo "deb http://apt.postgresql.org/pub/repos/apt \
$(lsb_release -cs)-pgdg main" > /etc/apt/sources.list.d/pgdg.list'

# Import repository signing key
wget -qO- https://www.postgresql.org/media/keys/ACCC4CF8.asc | \
  sudo tee /etc/apt/trusted.gpg.d/postgres.asc > /dev/null

# Update package lists again
echo "Updating package lists (with PostgreSQL repo)..."
sudo apt update -y

# Install PostgreSQL (latest version from repo)
echo "Installing PostgreSQL..."
sudo apt install -y postgresql postgresql-contrib

# Enable and start the PostgreSQL service
echo "Enabling and starting PostgreSQL service..."
sudo systemctl enable postgresql
sudo systemctl start postgresql

# Create database and user
echo "Creating database and user..."
sudo -u postgres psql <<EOF
-- Create user if not exists
DO \$\$
BEGIN
   IF NOT EXISTS (
      SELECT FROM pg_catalog.pg_roles WHERE rolname = 'root'
   ) THEN
      CREATE ROLE root WITH LOGIN PASSWORD 'groep14!';
   END IF;
END
\$\$;

-- Create database if not exists
DO \$\$
BEGIN
   IF NOT EXISTS (
      SELECT FROM pg_database WHERE datname = 'masterdb'
   ) THEN
      CREATE DATABASE masterdb OWNER root;
   END IF;
END
\$\$;

-- Grant privileges
GRANT ALL PRIVILEGES ON DATABASE masterdb TO root;
EOF

echo "============================================================"
echo " PostgreSQL installation completed!"
echo " Database: masterdb"
echo " User:     root"
echo " Password: groep14!"
echo "============================================================"

# Print PostgreSQL version to verify
psql --version
