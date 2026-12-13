#!/usr/bin/env bash
# mdty setup — creates ~/.bdutils/mdty data dirs and .env.example.
# Self-contained and idempotent.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
HOME_DIR="${HOME}/.bdutils/mdty"

mkdir -p "${HOME_DIR}/logs" "${HOME_DIR}/config"

if [[ ! -f "${HOME_DIR}/config/.env.example" ]]; then
  cat > "${HOME_DIR}/config/.env.example" <<'EOF'
# mdty runtime settings (MDTY_ prefix)
MDTY_LOG_LEVEL=INFO
EOF
fi

echo "mdty: home data dir ready at ${HOME_DIR}"
echo "mdty: run 'uv sync' in ${ROOT} to install"
