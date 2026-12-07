#!/usr/bin/env bash
# Grumpy Vet EXIF Inspector - uninstaller
# Removes everything the installer and the app created: the app, its launcher,
# the Python environment, and the downloaded AI models (about 6 GB).
#
#   bash uninstall_grader.sh            list what will go, ask, then remove
#   bash uninstall_grader.sh --dry-run  only list it, remove nothing
#   bash uninstall_grader.sh --yes      remove without asking
#
# Left alone on purpose:
#   - your project folder with the exif_inspector-NN.py files (your work)
#   - your photos
#   - model caches belonging to other programs
#   - system packages, unless you say yes when asked (other programs may use them)

set -u
DRY=0; YES=0
for a in "$@"; do
    case "$a" in
        --dry-run) DRY=1 ;;
        --yes|-y)  YES=1 ;;
        *) echo "Unknown option: $a"; exit 1 ;;
    esac
done

HF="${HF_HOME:-$HOME/.cache/huggingface}/hub"
TORCH_HUB="${TORCH_HOME:-$HOME/.cache/torch}/hub"
DESKTOP_DIR="$(xdg-user-dir DESKTOP 2>/dev/null || echo "$HOME/Desktop")"

TARGETS=()
add() { [ -e "$1" ] && TARGETS+=("$1"); }

# The app, its launcher and settings
add "$HOME/GrumpyVetEXIF"
add "$HOME/.local/share/applications/grumpy-vet-exif.desktop"
add "$DESKTOP_DIR/grumpy-vet-exif.desktop"
add "$HOME/Applications/Grumpy Vet EXIF Inspector.app"
add "$HOME/Desktop/Grumpy Vet EXIF Inspector.command"
add "$HOME/.config/Ultralytics"
add "$HOME/Library/Application Support/Ultralytics"

# The Python environment
add "$HOME/venvs/exif-grader"

# Downloaded models
add "$HOME/.exif-grader"                    # YOLO bird finder, saved bird list
add "$TORCH_HUB/pyiqa"                      # scoring models
add "$TORCH_HUB/clip/ViT-L-14.pt"           # the aesthetic scorer's CLIP model
add "$HOME/.cache/clip/ViT-L-14.pt"         # same model, if another CLIP loader fetched it
for d in "$HF"/models--imageomics--* "$HF"/models--timm--resnet50*; do
    add "$d"                                # BioCLIP 2 + species list, TOPIQ backbone
done

if [ ${#TARGETS[@]} -eq 0 ]; then
    echo "Nothing from Grumpy Vet EXIF Inspector was found. Already clean."
else
    echo "== These will be removed =="
    for t in "${TARGETS[@]}"; do
        printf "  %8s  %s\n" "$(du -sh "$t" 2>/dev/null | cut -f1)" "$t"
    done
    echo "  Total: $(du -shc "${TARGETS[@]}" 2>/dev/null | tail -n 1 | cut -f1)"

    if [ "$DRY" = 1 ]; then
        echo; echo "(Dry run: nothing was removed.)"
        exit 0
    fi
    if [ "$YES" = 0 ]; then
        echo; read -r -p "Remove all of the above? [y/N] " ans
        case "$ans" in y|Y|yes|YES) ;; *) echo "Cancelled. Nothing was removed."; exit 0 ;; esac
    fi
    for t in "${TARGETS[@]}"; do rm -rf -- "$t"; done
    rmdir "$HOME/venvs" "$TORCH_HUB/clip" 2>/dev/null     # only if now empty
    command -v update-desktop-database >/dev/null 2>&1 && \
        update-desktop-database "$HOME/.local/share/applications" >/dev/null 2>&1
    echo "Removed."
fi

# System packages the installer may have added (Linux only). Ask; default is no.
if [ "$DRY" = 0 ] && [ "$(uname)" = "Linux" ] && command -v apt >/dev/null 2>&1; then
    PKGS=""
    for p in python3-tk python3.12-venv libimage-exiftool-perl; do
        dpkg -s "$p" >/dev/null 2>&1 && PKGS="$PKGS $p"
    done
    if [ -n "$PKGS" ]; then
        echo
        echo "The installer also added these system packages:$PKGS"
        echo "Other programs may use them, so they're kept unless you say otherwise."
        if [ "$YES" = 0 ]; then
            read -r -p "Remove them too? [y/N] " ans
            case "$ans" in
                y|Y|yes|YES) sudo apt remove -y $PKGS && sudo apt autoremove -y ;;
                *) echo "Kept." ;;
            esac
        else
            echo "Kept (--yes never removes system packages)."
        fi
    fi
fi

echo
echo "Done. Your exif_inspector-NN.py files and your photos were not touched."
