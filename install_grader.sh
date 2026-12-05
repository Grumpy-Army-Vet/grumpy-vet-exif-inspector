#!/usr/bin/env bash
# Grumpy Vet EXIF Inspector - photo grading and bird ID setup
# Creates a private Python environment and installs the grading packages.
# Works on macOS (python.org Python) and Linux (Zorin/Ubuntu).
#
# Run with:   bash install_grader.sh
# To use a different Python:   PYTHON=python3.13 bash install_grader.sh

set -u

VENV="$HOME/venvs/exif-grader"
PYTHON="${PYTHON:-python3}"

echo "== Grumpy Vet EXIF Inspector: grading setup =="

# --- 0. System tools: ExifTool everywhere; Tk and venv support on Linux ---
if [ "$(uname)" = "Linux" ] && command -v apt >/dev/null 2>&1; then
    NEED=""
    "$PYTHON" -c "import tkinter" 2>/dev/null || NEED="$NEED python3-tk"
    # "venv --help" works even when ensurepip is missing, so test ensurepip itself
    "$PYTHON" -c "import ensurepip" 2>/dev/null || \
        NEED="$NEED python$("$PYTHON" -c 'import sys;print(f"{sys.version_info[0]}.{sys.version_info[1]}")')-venv"
    command -v exiftool >/dev/null 2>&1 || NEED="$NEED libimage-exiftool-perl"
    if [ -n "$NEED" ]; then
        echo "Installing system packages:$NEED (asks for your password)"
        sudo apt update && sudo apt install -y $NEED
    fi
elif ! command -v exiftool >/dev/null 2>&1; then
    if command -v brew >/dev/null 2>&1; then
        echo "Installing ExifTool with Homebrew..."
        brew install exiftool
    else
        echo "NOTE: ExifTool not found; install it from https://exiftool.org"
    fi
fi
command -v exiftool >/dev/null 2>&1 && echo "ExifTool: $(exiftool -ver)"

# --- 1. Check Python ---
if ! command -v "$PYTHON" >/dev/null 2>&1; then
    echo "ERROR: '$PYTHON' not found."
    exit 1
fi
echo "Using: $(command -v "$PYTHON")  ($("$PYTHON" --version 2>&1))"

if ! "$PYTHON" -c "import tkinter" 2>/dev/null; then
    echo "ERROR: this Python has no Tkinter."
    echo "  Linux fix: sudo apt install python3-tk"
    exit 1
fi

# --- 2. Create the virtual environment ---
if [ -d "$VENV" ] && [ ! -x "$VENV/bin/pip" ]; then
    echo "Removing a half-built environment from an earlier failed run..."
    rm -rf "$VENV"
fi
if [ -d "$VENV" ]; then
    echo "Environment already exists at $VENV - reusing it."
else
    echo "Creating environment at $VENV ..."
    mkdir -p "$(dirname "$VENV")"
    if ! "$PYTHON" -m venv "$VENV"; then
        echo "ERROR: could not create the environment."
        echo "  Linux fix: sudo apt install python3-venv  (or python3.12-venv)"
        exit 1
    fi
fi

PY="$VENV/bin/python"
"$PY" -m pip install --upgrade pip --quiet

# --- 3. Install packages one group at a time, keep going on failure ---
FAILED=()

install_group() {
    local label="$1"; shift
    echo
    echo "-- Installing $label: $* --"
    if "$PY" -m pip install --upgrade "$@"; then
        echo "   OK: $label"
    else
        echo "   FAILED: $label"
        FAILED+=("$label")
    fi
}

install_group "basics"            numpy pillow pillow-heif opencv-python truststore
# On Linux, plain "pip install torch" pulls the NVIDIA (CUDA) build: several GB
# of GPU libraries. Without an NVIDIA card, get the much smaller CPU-only build.
if [ "$(uname)" = "Linux" ] && ! command -v nvidia-smi >/dev/null 2>&1; then
    echo
    echo "No NVIDIA GPU found: using the CPU-only PyTorch build (much smaller download)."
    install_group "PyTorch" torch torchvision --index-url https://download.pytorch.org/whl/cpu
else
    install_group "PyTorch"           torch torchvision
fi
install_group "bird detection"    ultralytics
install_group "scoring models"    pyiqa
install_group "bird ID"           pybioclip
install_group "Spyder support"    spyder-kernels

# --- 4. Check that everything imports ---
echo
echo "== Checking installs =="
"$PY" - <<'EOF'
import importlib
checks = [("numpy", "numpy"), ("Pillow", "PIL"), ("pillow-heif", "pillow_heif"),
          ("OpenCV", "cv2"), ("PyTorch", "torch"), ("torchvision", "torchvision"),
          ("ultralytics", "ultralytics"), ("pyiqa", "pyiqa"), ("pybioclip", "bioclip"),
          ("spyder-kernels", "spyder_kernels"), ("Tkinter", "tkinter")]
for label, mod in checks:
    try:
        m = importlib.import_module(mod)
        print(f"  OK       {label:15} {getattr(m, '__version__', '')}")
    except Exception as e:
        print(f"  MISSING  {label:15} ({type(e).__name__}: {e})")

try:
    import torch
    if torch.backends.mps.is_available():
        print("\n  Graphics: Apple GPU (MPS) available")
    elif torch.cuda.is_available():
        print("\n  Graphics: NVIDIA GPU (CUDA) available")
    else:
        print("\n  Graphics: none - models will run on the processor (fine, just slower)")
except Exception:
    pass
EOF

# --- 5. Summary ---
echo
if [ ${#FAILED[@]} -eq 0 ]; then
    echo "== All done. =="
else
    echo "== Finished with problems in: ${FAILED[*]} =="
    echo "Copy the error lines above and send them along."
    echo "If the problem is Python 3.14 support, rerun with Python 3.13:"
    echo "    rm -rf \"$VENV\""
    echo "    PYTHON=python3.13 bash install_grader.sh"
fi
echo
echo "Environment Python (for Spyder's interpreter setting):"
echo "    $PY"
