#!/usr/bin/env bash
# mdtyparse setup — creates ~/.bdutils/mdtyparse data dirs and .env.example.
# Self-contained and idempotent; also run by the monorepo root setup.sh.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
HOME_DIR="${HOME}/.bdutils/mdtyparse"

mkdir -p "${HOME_DIR}/logs" "${HOME_DIR}/config"

if [[ ! -f "${HOME_DIR}/config/.env.example" ]]; then
  cat > "${HOME_DIR}/config/.env.example" <<'EOF'
# mdtyparse runtime settings (MDTY_ prefix)
MDTY_LOG_LEVEL=INFO
EOF
fi

echo "mdtyparse: home data dir ready at ${HOME_DIR}"
echo "mdtyparse: run 'uv sync' in ${ROOT} to install"
