#!/usr/bin/env bash
# Install SafetyX into the current Python environment.
set -euo pipefail

cd "$(dirname "$0")"

cat <<'BANNER'
__________________________________________________
                                                  
    /                            /                
---/__----__----__---)__--_/_---/----__---__---__-
  /   ) /___) /   ) /   ) /    /   /___) (_ ` (_ `
_/___/_(___ _(___(_/_____(_ __/___(___ _(__)_(__)_
          CythonX SafetyX Installation
BANNER

PYTHON="${PYTHON:-python3}"

"$PYTHON" -m pip install --upgrade pip
"$PYTHON" -m pip install --upgrade .

"$PYTHON" -W error::SyntaxWarning -c "import safety.tools; print('SafetyX installed successfully')"
