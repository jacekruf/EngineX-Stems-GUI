#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-or-later
set -euo pipefail

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

if [[ "$(uname -s)" != "Linux" ]]; then
    echo "This installer supports Linux only." >&2
    exit 1
fi
if [[ "$(uname -m)" != "x86_64" ]]; then
    echo "This EngineX installer package currently supports Linux x86_64 (amd64) only." >&2
    exit 1
fi

missing=()
for file in \
    "enginex_stems_installer_gui.py" \
    "payload/enginex_stems_qt.py" \
    "payload/start-gui.sh" \
    "payload/icons/enginex-stems.svg"; do
    [[ -f "$file" ]] || missing+=("$file")
done
if ((${#missing[@]})); then
    printf 'Installer package is incomplete. Missing file(s):\n' >&2
    printf '  %s\n' "${missing[@]}" >&2
    echo "Please extract the complete EngineX-Stems-GUI-Installer-GUI ZIP before running it." >&2
    exit 1
fi

if [[ "$EUID" -eq 0 ]]; then
    echo "Do not run this GUI installer as root. Run it as your normal desktop user." >&2
    exit 1
fi

if ! command -v python3 >/dev/null 2>&1; then
    echo "Python 3 is missing. The installer will try to install it with your distribution package manager." >&2
fi

# Read distro identifiers without assuming that every distribution has the same package manager.
if [[ -r /etc/os-release ]]; then
    # shellcheck disable=SC1091
    . /etc/os-release
else
    ID=unknown
    ID_LIKE=
fi
DISTRO_IDS=" ${ID:-} ${ID_LIKE:-} "

if [[ "$DISTRO_IDS" == *" debian "* || "$DISTRO_IDS" == *" ubuntu "* ]] || command -v apt-get >/dev/null 2>&1; then
    PACKAGE_FAMILY=debian
elif [[ "$DISTRO_IDS" == *" fedora "* || "$DISTRO_IDS" == *" rhel "* || "$DISTRO_IDS" == *" centos "* ]] || command -v dnf >/dev/null 2>&1; then
    PACKAGE_FAMILY=fedora
elif [[ "$DISTRO_IDS" == *" arch "* || "$DISTRO_IDS" == *" cachyos "* || "$DISTRO_IDS" == *" manjaro "* ]] || command -v pacman >/dev/null 2>&1; then
    PACKAGE_FAMILY=arch
else
    echo "Unsupported Linux distribution: ${PRETTY_NAME:-${ID:-unknown}}" >&2
    echo "Supported families: Debian/Ubuntu, Fedora/RHEL, and Arch/CachyOS." >&2
    exit 1
fi

as_root() {
    if [[ "$EUID" -eq 0 ]]; then
        "$@"
    elif command -v sudo >/dev/null 2>&1; then
        sudo "$@"
    elif command -v pkexec >/dev/null 2>&1; then
        pkexec "$@"
    else
        echo "Administrator access is required to install system dependencies. Install sudo or polkit (pkexec), then run the installer again." >&2
        return 1
    fi
}

install_system_dependencies() {
    case "$PACKAGE_FAMILY" in
        debian)
            echo "Detected Debian/Ubuntu family. Installing Python, polkit and Qt runtime libraries…"
            as_root apt-get update
            as_root env DEBIAN_FRONTEND=noninteractive apt-get install -y \
                python3 python3-venv python3-pip \
                pkexec polkitd \
                libgl1 libegl1 libfontconfig1 libdbus-1-3 \
                libxkbcommon-x11-0 libxcb1 libxcb-util1 libxcb-cursor0 libxcb-icccm4 \
                libxcb-image0 libxcb-keysyms1 libxcb-randr0 libxcb-render-util0 \
                libxcb-shape0 libxcb-shm0 libxcb-sync1 libxcb-xfixes0 \
                libxcb-render0 libxcb-glx0 libxcb-xinerama0 libxcb-xkb1 libxcb-xinput0 libx11-xcb1 \
                libwayland-client0 libwayland-cursor0 libwayland-egl1 \
                xdg-user-dirs xdg-utils desktop-file-utils hicolor-icon-theme
            ;;
        fedora)
            echo "Detected Fedora/RHEL family. Installing Python, polkit and Qt runtime libraries…"
            if command -v dnf5 >/dev/null 2>&1; then
                as_root dnf5 install -y \
                    python3 python3-pip polkit \
                    mesa-libGL mesa-libEGL fontconfig dbus-libs \
                    libxkbcommon libxkbcommon-x11 libxcb xcb-util libX11-xcb \
                    xcb-util-cursor xcb-util-wm xcb-util-image xcb-util-keysyms xcb-util-renderutil \
                    libwayland-client libwayland-cursor \
                    xdg-user-dirs xdg-utils desktop-file-utils hicolor-icon-theme
            else
                as_root dnf install -y \
                    python3 python3-pip polkit \
                    mesa-libGL mesa-libEGL fontconfig dbus-libs \
                    libxkbcommon libxkbcommon-x11 libxcb xcb-util libX11-xcb \
                    xcb-util-cursor xcb-util-wm xcb-util-image xcb-util-keysyms xcb-util-renderutil \
                    libwayland-client libwayland-cursor \
                    xdg-user-dirs xdg-utils desktop-file-utils hicolor-icon-theme
            fi
            ;;
        arch)
            echo "Detected Arch family. Installing Python, polkit and Qt runtime libraries…"
            as_root pacman -S --needed --noconfirm \
                python python-pip polkit \
                mesa libglvnd fontconfig dbus \
                libxkbcommon libxcb libx11 xcb-util \
                xcb-util-cursor xcb-util-wm xcb-util-image xcb-util-keysyms xcb-util-renderutil \
                wayland xdg-user-dirs xdg-utils desktop-file-utils hicolor-icon-theme
            ;;
    esac
}

install_system_dependencies

if ! command -v pkexec >/dev/null 2>&1; then
    echo "Warning: pkexec is not available. Installation into /opt will need a working polkit setup." >&2
fi

if ! command -v python3 >/dev/null 2>&1; then
    echo "Python 3 is still unavailable after installing system dependencies." >&2
    exit 1
fi

PY_VERSION="$(python3 -c 'import sys; print("%d.%d" % sys.version_info[:2])')"
if ! python3 -c 'import sys; raise SystemExit(sys.version_info < (3, 10))'; then
    echo "Python 3.10 or newer is required for the current PySide6 release (found $PY_VERSION)." >&2
    echo "Install a newer Python 3 and run this installer again." >&2
    exit 1
fi

DATA_HOME="${XDG_DATA_HOME:-$HOME/.local/share}"
if [[ "$DATA_HOME" != /* ]]; then
    DATA_HOME="$HOME/.local/share"
fi
VENV_DIR="$DATA_HOME/enginex-stems-gui/venv"
VENV_PYTHON="$VENV_DIR/bin/python"
mkdir -p "$(dirname "$VENV_DIR")"

if [[ ! -x "$VENV_PYTHON" ]] || ! "$VENV_PYTHON" -c 'import PySide6.QtWidgets' >/dev/null 2>&1; then
    echo "Preparing the EngineX Stems GUI Python environment…"
    if [[ -d "$VENV_DIR" ]] && ! "$VENV_PYTHON" -c 'import pip' >/dev/null 2>&1; then
        rm -rf -- "$VENV_DIR"
    fi
    python3 -m venv "$VENV_DIR"
    "$VENV_PYTHON" -m pip install --upgrade pip
    "$VENV_PYTHON" -m pip install 'PySide6-Essentials>=6.8,<7'
fi

if ! "$VENV_PYTHON" -c 'from PySide6.QtWidgets import QApplication' >/dev/null 2>&1; then
    echo "PySide6 could not be imported from the installer's virtual environment." >&2
    echo "Check the pip error above and your distribution's Qt runtime libraries." >&2
    exit 1
fi

export ENGINEX_GUI_PYTHON="$VENV_PYTHON"
exec "$VENV_PYTHON" "$SCRIPT_DIR/enginex_stems_installer_gui.py"
