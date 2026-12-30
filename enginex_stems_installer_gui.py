#!/usr/bin/env python3
"""Graphical installer for EngineX Stems GUI on Debian, Fedora and Arch Linux."""
# SPDX-License-Identifier: GPL-3.0-or-later
from __future__ import annotations

import hashlib
import json
import os
import re
import platform
import shlex
import shutil
import subprocess
import sys
import tarfile
import tempfile
import urllib.request
from pathlib import Path, PurePosixPath

from PySide6.QtCore import Qt, QThread, Signal
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QApplication, QFileDialog, QGridLayout, QGroupBox, QHBoxLayout, QLabel,
    QLineEdit, QMainWindow, QMessageBox, QPlainTextEdit, QProgressBar,
    QPushButton, QVBoxLayout, QWidget,
)

APP_TITLE = "EngineX Stems GUI Installer"
ENGINE_X_RELEASE_API = "https://api.github.com/repos/Cd1s/EngineX-OS/releases/latest"
# Known-good fallback for the current r10 release. Used only when the GitHub
# latest-release API itself cannot be reached; release metadata/checksum errors
# after a successful API response fail closed instead of silently downgrading.
ENGINE_X_FALLBACK = {
    "tag": "v5.4.0.5-r10",
    "name": "EngineX-Installer-5.4.0.5-linux-amd64.tar.gz",
    "url": "https://github.com/Cd1s/EngineX-OS/releases/download/v5.4.0.5-r10/EngineX-Installer-5.4.0.5-linux-amd64.tar.gz",
    "sha256": "edf321af9ab48061d6422e56d4efd72dbe8f19c05d4bfaf4b25dddb1b3f78113",
}
PROJECT_ICON_URL = "https://raw.githubusercontent.com/jacekruf/EngineX-Stems-GUI/main/payload/icons/enginex-stems.svg"
DEFAULT_DESTINATION = "/opt/enginex-stems-gui"
WORKER_FILES = (
    "drive_stems.py",
    "worker.py",
    "run-home-worker.sh",
    "engine_aac.py",
    "official.py",
)
GUI_FILES = (
    "enginex_stems_qt.py",
    "start-gui.sh",
    "enginex_stems_progress_worker.py",
    "prepare_gui_worker.py",
    "enginex_stems_progress_dialog.py",
)
INSTALL_MARKER = ".enginex-stems-gui-install"


def locate_gui_source(installer_dir: Path) -> Path | None:
    """Find the GUI payload shipped inside this installer ZIP or in a source checkout."""
    candidates = (
        installer_dir / "payload",
        installer_dir,
        installer_dir / "EngineX-Stems-GUI",
        installer_dir.parent,
    )
    for candidate in candidates:
        icon = candidate / "icons" / "enginex-stems.svg"
        if all((candidate / name).is_file() for name in GUI_FILES) and icon.is_file():
            return candidate.resolve()
    return None


def package_root_from_selection(selected: Path) -> Path | None:
    """Accept either the archive root or its stems/ directory."""
    selected = selected.expanduser().resolve()
    candidates = [selected]
    if selected.name.lower() == "stems":
        candidates.append(selected.parent)
    for root in candidates:
        stems = root / "stems"
        if (root / "enginex-installer").is_file() and stems.is_dir():
            if all((stems / name).is_file() for name in WORKER_FILES):
                return root
    return None


def validate_archive_root(root: Path) -> None:
    if not (root / "enginex-installer").is_file():
        raise RuntimeError("The EngineX installer executable was not found in the package root.")
    stems = root / "stems"
    missing = [name for name in WORKER_FILES if not (stems / name).is_file()]
    if missing:
        raise RuntimeError("The package's stems/ folder is missing: " + ", ".join(missing))


def safe_extract_tar(archive: Path, destination: Path) -> None:
    """Extract a verified tarball while rejecting path traversal and unsafe links."""
    destination.mkdir(parents=True, exist_ok=True)
    root = destination.resolve()
    with tarfile.open(archive, "r:gz") as tf:
        members = tf.getmembers()
        for member in members:
            raw = member.name
            path = PurePosixPath(raw)
            if path.is_absolute() or ".." in path.parts:
                raise RuntimeError(f"Unsafe path in downloaded archive: {raw}")
            # The official release archive is built from ordinary files/directories.
            # Reject links and special files so extraction cannot redirect writes.
            if member.issym() or member.islnk() or not (member.isfile() or member.isdir()):
                raise RuntimeError(f"Unexpected link or special file in archive: {raw}")
            target = (root / Path(*[p for p in path.parts if p not in ("", ".")])).resolve()
            if os.path.commonpath((str(root), str(target))) != str(root):
                raise RuntimeError(f"Archive path escapes the install directory: {raw}")
        for member in members:
            path = PurePosixPath(member.name)
            parts = [p for p in path.parts if p not in ("", ".")]
            if not parts:
                continue
            target = root.joinpath(*parts)
            if member.isdir():
                target.mkdir(parents=True, exist_ok=True)
                try:
                    target.chmod(member.mode & 0o777)
                except OSError:
                    pass
            else:
                target.parent.mkdir(parents=True, exist_ok=True)
                source = tf.extractfile(member)
                if source is None:
                    raise RuntimeError(f"Could not read archive member: {member.name}")
                with source, target.open("wb") as output:
                    shutil.copyfileobj(source, output)
                target.chmod(member.mode & 0o777)


def download_project_icon(destination: Path) -> bool:
    """Try to fetch the current repository SVG; return False when offline."""
    request = urllib.request.Request(
        PROJECT_ICON_URL,
        headers={"User-Agent": "EngineX-Stems-GUI-Installer/1.0"},
    )
    try:
        with urllib.request.urlopen(request, timeout=15) as response:
            data = response.read(2 * 1024 * 1024 + 1)
        if len(data) > 2 * 1024 * 1024 or b"<svg" not in data[:4096]:
            raise RuntimeError("The project icon download was not a valid SVG file.")
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_bytes(data)
        return True
    except Exception:
        return False


def is_managed_install(destination: Path) -> bool:
    """Return True only for an EngineX Stems GUI folder managed by this installer."""
    destination = destination.expanduser().resolve()
    marker = destination / INSTALL_MARKER
    try:
        lines = marker.read_text(encoding="utf-8").splitlines()
        if "product=EngineX-Stems-GUI" in lines and f"install_dir={destination}" in lines:
            return True
    except OSError:
        pass

    # Allow upgrades from the first multi-distro installer, which predates the marker.
    stems = destination / "stems"
    return (
        (destination / "enginex-installer").is_file()
        and (stems / "enginex_stems_qt.py").is_file()
        and (stems / "worker.py").is_file()
        and (stems / "run-home-worker.sh").is_file()
    )


def build_uninstaller(installation_root: Path) -> str:
    """Generate an uninstaller that removes the complete managed installation."""
    install_dir = installation_root.expanduser().resolve()
    data_home = Path(os.environ.get("XDG_DATA_HOME", str(Path.home() / ".local/share"))).expanduser()
    if not data_home.is_absolute():
        data_home = Path.home() / ".local/share"
    data_home = data_home.resolve()
    desktop_dir = get_desktop_dir().expanduser().resolve()
    cache_dir = (Path.home() / ".cache/enginex-stems-gui-installer").resolve()
    install_literal = shlex.quote(str(install_dir))
    data_home_literal = shlex.quote(str(data_home))
    desktop_dir_literal = shlex.quote(str(desktop_dir))
    cache_dir_literal = shlex.quote(str(cache_dir))
    lines = [
        "#!/usr/bin/env bash",
        "set -euo pipefail",
        "",
        f"INSTALL_DIR={install_literal}",
        f'MARKER="$INSTALL_DIR/{INSTALL_MARKER}"',
        f"DATA_HOME={data_home_literal}",
        f"DESKTOP_DIR={desktop_dir_literal}",
        f"CACHE_DIR={cache_dir_literal}",
        'APPLICATIONS_DIR="$DATA_HOME/applications"',
        'DESKTOP_FILE="$APPLICATIONS_DIR/enginex-stems.desktop"',
        'ICON_FILE="$DATA_HOME/icons/hicolor/scalable/apps/enginex-stems.svg"',
        'RUNTIME_DIR="$DATA_HOME/enginex-stems-gui"',
        "",
        "printf '%s\\n' \"EngineX Stems GUI — Complete Uninstaller\" \"----------------------------------------\"",
        "printf 'Installation folder: %s\\n\\n' \"$INSTALL_DIR\"",
        "printf '%s\\n' \"WARNING: This removes the entire installation folder, including the EngineX-OS installer, worker scripts and GUI files.\"",
        "printf '%s\\n' \"It does not remove the original extracted package you may have selected as the source.\"",
        "printf '%s\\n\\n' \"System packages such as Python, Qt runtime libraries and Polkit are left installed because other applications may use them.\"",
        "",
        'case "$INSTALL_DIR" in',
        '    /|/opt|/usr|/var|/etc|/home|/root|/boot|/bin|/sbin|/lib|/lib64|/run|/tmp|"$HOME")',
        '        echo "Safety check failed: refusing to remove a system or home directory." >&2',
        "        exit 1",
        "        ;;",
        "esac",
        'if [[ ! -d "$INSTALL_DIR" || ! -f "$MARKER" ]] || ! grep -Fqx -- "product=EngineX-Stems-GUI" "$MARKER" || ! grep -Fqx -- "install_dir=$INSTALL_DIR" "$MARKER"; then',
        '    echo "Safety check failed: this folder is not marked as the EngineX Stems GUI installation." >&2',
        '    echo "Nothing has been removed." >&2',
        "    exit 1",
        "fi",
        "",
        'read -r -p "Permanently remove this complete installation? [y/N] " ANSWER',
        "case \"$ANSWER\" in",
        '    [Yy]|[Yy][Ee][Ss]) ;;',
        '    *) echo "Uninstall cancelled."; exit 0 ;;',
        "esac",
        "",
        '# Leave the application folder before removing it; this also permits running',
        "# the uninstaller from inside the installation's stems/ directory.",
        'cd "$HOME"',
        'INSTALL_PARENT="$(dirname -- "$INSTALL_DIR")"',
        'if [[ -w "$INSTALL_PARENT" ]]; then',
        '    rm -rf -- "$INSTALL_DIR"',
        'elif command -v pkexec >/dev/null 2>&1; then',
        '    pkexec /usr/bin/rm -rf -- "$INSTALL_DIR"',
        'elif command -v sudo >/dev/null 2>&1; then',
        '    sudo /usr/bin/rm -rf -- "$INSTALL_DIR"',
        "else",
        '    echo "Cannot remove $INSTALL_DIR: administrator permission is required. Install pkexec or sudo and run this script again." >&2',
        "    exit 1",
        "fi",
        "",
        'rm -f -- "$DESKTOP_FILE" "$ICON_FILE"',
        'rm -f -- "$DESKTOP_DIR/EngineX Stems.desktop"',
        'if [[ -d "$RUNTIME_DIR" ]]; then rm -rf -- "$RUNTIME_DIR"; fi',
        'if [[ -d "$CACHE_DIR" ]]; then rm -rf -- "$CACHE_DIR"; fi',
        "",
        'if command -v update-desktop-database >/dev/null 2>&1; then',
        '    update-desktop-database "$APPLICATIONS_DIR" >/dev/null 2>&1 || true',
        "fi",
        'if command -v gtk-update-icon-cache >/dev/null 2>&1; then',
        '    gtk-update-icon-cache -f -t "$DATA_HOME/icons/hicolor" >/dev/null 2>&1 || true',
        "fi",
        "",
        "echo",
        "printf '%s\\n' \"Uninstall complete. The complete installation folder, application shortcuts, icon, GUI Python environment and installer download cache have been removed.\"",
        "printf '%s\\n' \"System dependencies were left installed.\"",
        "",
    ]
    return "\n".join(lines)


def copy_gui_into_stems(
    project_dir: Path, installer_root: Path, installation_root: Path, log=None
) -> Path:
    """Copy only GUI-specific files; keep the worker copies from EngineX-OS intact."""
    missing = [name for name in GUI_FILES if not (project_dir / name).is_file()]
    icon = project_dir / "icons" / "enginex-stems.svg"
    if missing or not icon.is_file():
        details = missing + ([] if icon.is_file() else ["icons/enginex-stems.svg"])
        raise RuntimeError(
            "Run this installer from the EngineX-Stems-GUI project folder. Missing: "
            + ", ".join(details)
        )

    stems_dir = installer_root / "stems"
    validate_archive_root(installer_root)
    for name in GUI_FILES:
        shutil.copy2(project_dir / name, stems_dir / name)
        if name.endswith(".sh") or name.endswith(".py"):
            (stems_dir / name).chmod((stems_dir / name).stat().st_mode | 0o111)
    # Prepare an optional telemetry-enabled copy of the official launcher.
    # Never modify the original EngineX worker.
    helper = stems_dir / "prepare_gui_worker.py"
    official_worker = stems_dir / "run-home-worker.sh"
    gui_worker = stems_dir / "run-home-worker-gui.sh"

    try:
        python_executable = shutil.which("python3")
        if not python_executable:
            raise OSError("Python 3 was not found on PATH.")

        result = subprocess.run(
            [
                python_executable,
                str(helper),
                str(official_worker),
                str(gui_worker),
            ],
            capture_output=True,
            text=True,
            check=False,
        )

        if result.returncode == 0 and gui_worker.is_file():
            if log:
                log("Prepared detailed-progress worker launcher.")
        else:
            detail = (result.stderr or result.stdout).strip()
            if log:
                log(
                    "Detailed telemetry unavailable; "
                    "the original EngineX worker will be used. "
                    + detail
                )

    except OSError as exc:
        if log:
            log(
                "Could not prepare detailed-progress launcher: "
                + str(exc)
            )

    icon_dir = stems_dir / "icons"
    icon_dir.mkdir(parents=True, exist_ok=True)
    installed_icon = icon_dir / "enginex-stems.svg"
    if download_project_icon(installed_icon):
        if log:
            log("Downloaded the current EngineX Stems SVG icon from GitHub.")
    else:
        shutil.copy2(icon, installed_icon)
        if log:
            log("Using the bundled SVG icon (GitHub icon could not be reached).")

    # Remove the entire dedicated installation folder, not just the GUI files.
    uninstaller = stems_dir / "uninstall-enginex-stems.sh"
    uninstaller.write_text(build_uninstaller(installation_root), encoding="utf-8")
    uninstaller.chmod(0o755)
    return stems_dir


def nearest_writable_parent(path: Path) -> Path:
    probe = path if path.exists() else path.parent
    while not probe.exists() and probe != probe.parent:
        probe = probe.parent
    return probe


def privileged_copy(source: Path, destination: Path) -> None:
    """Copy staged files, using a polkit prompt for protected destinations such as /opt."""
    destination = destination.expanduser()
    parent = nearest_writable_parent(destination)
    if os.access(parent, os.W_OK) and (not destination.exists() or os.access(destination, os.W_OK)):
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copytree(source, destination, dirs_exist_ok=True, copy_function=shutil.copy2)
        return

    pkexec = shutil.which("pkexec")
    if not pkexec:
        raise RuntimeError(
            "This destination needs administrator permission, but pkexec was not found. "
            "Install polkit or choose a folder you can write to."
        )

    helper_dir = Path(tempfile.mkdtemp(prefix="enginex-stems-install-helper-"))
    helper = helper_dir / "copy-install.sh"
    helper.write_text(
        "#!/usr/bin/env bash\n"
        "set -euo pipefail\n"
        "src=$1\n"
        "dst=$2\n"
        "install -d -m 0755 -- \"$dst\"\n"
        "cp -a -- \"$src/.\" \"$dst/\"\n",
        encoding="utf-8",
    )
    helper.chmod(0o700)
    try:
        result = subprocess.run(
            [pkexec, "/bin/bash", str(helper), str(source), str(destination)],
            check=False,
        )
        if result.returncode != 0:
            raise RuntimeError(
                "Administrator-authorised copy did not complete. "
                "You may have cancelled the permission prompt."
            )
    finally:
        shutil.rmtree(helper_dir, ignore_errors=True)


def desktop_quote(value: str) -> str:
    """Quote a path as one Desktop Entry Exec argument."""
    escaped = value.replace("\\", "\\\\").replace('"', '\\"').replace("`", "\\`").replace("$", "\\$")
    return f'"{escaped}"'


def get_desktop_dir() -> Path:
    try:
        result = subprocess.run(
            ["xdg-user-dir", "DESKTOP"], capture_output=True, text=True, check=False
        )
        if result.returncode == 0 and result.stdout.strip():
            return Path(result.stdout.strip()).expanduser()
    except OSError:
        pass
    return Path.home() / "Desktop"


def create_shortcuts(installed_root: Path) -> list[Path]:
    stems_dir = installed_root / "stems"
    script = stems_dir / "enginex_stems_qt.py"
    icon_source = stems_dir / "icons" / "enginex-stems.svg"
    if not script.is_file() or not icon_source.is_file():
        raise RuntimeError("The installed GUI script or SVG icon is missing after installation.")

    data_home = Path(os.environ.get("XDG_DATA_HOME", str(Path.home() / ".local/share"))).expanduser()
    if not data_home.is_absolute():
        data_home = Path.home() / ".local/share"
    icon_dir = data_home / "icons/hicolor/scalable/apps"
    applications_dir = data_home / "applications"
    icon_dir.mkdir(parents=True, exist_ok=True)
    applications_dir.mkdir(parents=True, exist_ok=True)
    shutil.copy2(icon_source, icon_dir / "enginex-stems.svg")

    # Prefer the persistent GUI venv used by run-installer.sh. Never use
    # sys.executable here: in an AppImage it points into the temporary mount.
    data_home = Path(
        os.environ.get("XDG_DATA_HOME", str(Path.home() / ".local/share"))
    ).expanduser()
    if not data_home.is_absolute():
        data_home = Path.home() / ".local/share"

    candidates = [
        Path(os.environ["ENGINEX_GUI_PYTHON"]).expanduser()
        if os.environ.get("ENGINEX_GUI_PYTHON")
        else None,
        data_home / "enginex-stems-gui/venv/bin/python",
        Path(shutil.which("python3")) if shutil.which("python3") else None,
    ]
    python_executable = next(
        (
            candidate.resolve()
            for candidate in candidates
            if candidate is not None
            and candidate.is_file()
            and os.access(candidate, os.X_OK)
        ),
        None,
    )
    if python_executable is None:
        raise RuntimeError(
            "Could not find a usable Python interpreter for the installed GUI."
        )
    exec_line = (
        f"Exec={desktop_quote(str(python_executable))} "
        f"{desktop_quote(str(script))}"
    )
    desktop_text = (
        "[Desktop Entry]\n"
        "Version=1.0\n"
        "Type=Application\n"
        "Name=EngineX Stems\n"
        "Comment=Generate and manage Engine DJ Stems\n"
        f"{exec_line}\n"
        f"Path={stems_dir}\n"
        "Icon=enginex-stems\n"
        "Terminal=false\n"
        "Categories=AudioVideo;Audio;\n"
        "StartupWMClass=enginex-stems\n"
    )
    app_entry = applications_dir / "enginex-stems.desktop"
    app_entry.write_text(desktop_text, encoding="utf-8")
    app_entry.chmod(0o644)

    created = [app_entry, icon_dir / "enginex-stems.svg"]
    desktop_dir = get_desktop_dir()
    desktop_dir.mkdir(parents=True, exist_ok=True)
    desktop_shortcut = desktop_dir / "EngineX Stems.desktop"
    desktop_shortcut.write_text(desktop_text, encoding="utf-8")
    desktop_shortcut.chmod(0o755)
    created.append(desktop_shortcut)

    for command, args in (
        ("update-desktop-database", [str(applications_dir)]),
        ("gtk-update-icon-cache", ["-f", "-t", str(icon_dir.parents[1])]),
    ):
        executable = shutil.which(command)
        if executable:
            subprocess.run([executable, *args], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)
    return created


def _sha256_for_asset(checksum_text: str, asset_name: str) -> str:
    """Read a single SHA256SUMS.txt entry for an exact release asset filename."""
    matches: list[str] = []
    for line in checksum_text.splitlines():
        match = re.match(r"^[ \t]*([0-9a-fA-F]{64})[ \t]+\*?(.+?)[ \t]*$", line)
        if match and Path(match.group(2).strip()).name == asset_name:
            matches.append(match.group(1).lower())
    if len(matches) != 1:
        raise RuntimeError(
            f"Expected exactly one SHA-256 entry for {asset_name} in SHA256SUMS.txt; "
            f"found {len(matches)}. The release package has not been installed."
        )
    return matches[0]


def resolve_latest_enginex_linux_package(log=None) -> dict[str, str]:
    """Resolve the latest stable Linux x86_64 asset and its release checksum."""
    request = urllib.request.Request(
        ENGINE_X_RELEASE_API,
        headers={
            "User-Agent": "EngineX-Stems-GUI-Installer/1.0",
            "Accept": "application/vnd.github+json",
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=20) as response:
            release = json.loads(response.read().decode("utf-8"))
    except Exception as exc:
        if log:
            log(
                "Could not query GitHub's latest-release API; using the pinned, "
                f"SHA-256-verified fallback {ENGINE_X_FALLBACK['tag']}. Reason: {exc}"
            )
        return dict(ENGINE_X_FALLBACK)

    if release.get("draft") or release.get("prerelease"):
        raise RuntimeError("GitHub did not return a published stable EngineX-OS release.")
    tag = release.get("tag_name")
    assets = release.get("assets")
    if not isinstance(tag, str) or not tag or not isinstance(assets, list):
        raise RuntimeError("GitHub latest-release metadata is incomplete; refusing an unverified package.")

    package_assets = [
        asset for asset in assets
        if isinstance(asset, dict)
        and re.fullmatch(r"EngineX-Installer-.+-linux-amd64\.tar\.gz", str(asset.get("name", "")))
    ]
    sums_assets = [
        asset for asset in assets
        if isinstance(asset, dict) and asset.get("name") == "SHA256SUMS.txt"
    ]
    if len(package_assets) != 1 or len(sums_assets) != 1:
        raise RuntimeError(
            f"Latest stable release {tag} must contain exactly one Linux x86_64 installer "
            "and one SHA256SUMS.txt asset. Refusing to install an ambiguous release."
        )

    package = package_assets[0]
    sums_url = sums_assets[0].get("browser_download_url")
    package_url = package.get("browser_download_url")
    package_name = package.get("name")
    for url in (sums_url, package_url):
        if not isinstance(url, str) or not url.startswith("https://github.com/"):
            raise RuntimeError("GitHub returned an unexpected release asset URL; refusing the download.")

    sums_request = urllib.request.Request(
        sums_url, headers={"User-Agent": "EngineX-Stems-GUI-Installer/1.0"}
    )
    with urllib.request.urlopen(sums_request, timeout=30) as response:
        checksum_text = response.read().decode("utf-8")
    digest = _sha256_for_asset(checksum_text, package_name)
    if log:
        log(f"Latest stable EngineX-OS release: {tag}")
        log(f"Selected package: {package_name}")
        log("SHA-256 was read from that release's SHA256SUMS.txt.")
    return {"tag": tag, "name": package_name, "url": package_url, "sha256": digest}


class InstallWorker(QThread):
    progress = Signal(int)
    log = Signal(str)
    completed = Signal(bool, str)

    def __init__(self, source_folder: str, destination: str, project_dir: Path):
        super().__init__()
        self.source_folder = source_folder.strip()
        self.destination = Path(destination).expanduser()
        self.project_dir = project_dir

    def _download(self, download_path: Path, package: dict[str, str]) -> None:
        self.log.emit(f"Downloading the official EngineX-OS package ({package['tag']})…")
        request = urllib.request.Request(
            package["url"],
            headers={"User-Agent": "EngineX-Stems-GUI-Installer/1.0"},
        )
        with urllib.request.urlopen(request, timeout=45) as response, download_path.open("wb") as output:
            total = int(response.headers.get("Content-Length") or 0)
            received = 0
            while True:
                chunk = response.read(1024 * 256)
                if not chunk:
                    break
                output.write(chunk)
                received += len(chunk)
                if total:
                    self.progress.emit(min(45, int(received * 45 / total)))
        digest = hashlib.sha256(download_path.read_bytes()).hexdigest()
        if digest.lower() != package["sha256"].lower():
            raise RuntimeError(
                "The downloaded installer failed SHA-256 verification. "
                f"Expected {package['sha256']} but received {digest}. "
                "The file has not been installed."
            )
        self.log.emit("Download complete; SHA-256 checksum verified.")

    def run(self):
        try:
            if sys.platform != "linux" or platform.machine().lower() not in ("x86_64", "amd64"):
                raise RuntimeError("This installer package is for Linux x86_64 (amd64) only.")
            if not self.destination.is_absolute():
                raise RuntimeError("Choose an absolute installation path.")
            if self.destination.is_symlink():
                raise RuntimeError("Choose a real installation folder, not a symbolic link.")
            self.destination = self.destination.resolve()
            forbidden_destinations = {
                Path("/"), Path("/home"), Path("/opt"), Path("/usr"),
                Path("/var"), Path("/etc"), Path("/bin"), Path("/sbin"),
                Path("/lib"), Path("/lib64"), Path("/boot"), Path("/root"),
                Path("/run"), Path("/tmp"), Path.home(),
            }
            if self.destination in forbidden_destinations:
                raise RuntimeError(
                    "Choose a dedicated installation folder, for example "
                    "/opt/enginex-stems-gui, not a system directory itself."
                )
            if self.destination.exists() and not self.destination.is_dir():
                raise RuntimeError("The installation destination exists but is not a directory.")
            if (
                self.destination.exists()
                and any(self.destination.iterdir())
                and not is_managed_install(self.destination)
            ):
                raise RuntimeError(
                    "The destination is not an existing EngineX Stems GUI installation.\n\n"
                    "To protect unrelated files, choose an empty folder or the previous EngineX Stems GUI installation folder."
                )

            gui_source_dir = locate_gui_source(self.project_dir)
            if gui_source_dir is None:
                raise RuntimeError(
                    "The GUI installer package is missing its bundled program files.\n\n"
                    "Expected payload/enginex_stems_qt.py, payload/start-gui.sh and "
                    "payload/icons/enginex-stems.svg.\n\n"
                    "Please extract the complete EngineX-Stems-GUI-Installer-GUI ZIP and "
                    "run run-installer.sh from that extracted folder."
                )

            engine_release_tag = "local package (user selected)"
            with tempfile.TemporaryDirectory(prefix="enginex-stems-gui-") as temporary:
                temporary_dir = Path(temporary)
                staged_root = temporary_dir / "package"
                staged_root.mkdir()

                if self.source_folder:
                    selected = Path(self.source_folder).expanduser()
                    source_root = package_root_from_selection(selected)
                    if source_root is None:
                        raise RuntimeError(
                            "The selected folder is not a complete extracted EngineX installer package. "
                            "Choose its root (containing enginex-installer and stems/), or choose the stems/ folder."
                        )
                    self.log.emit(f"Using the existing EngineX package: {source_root}")
                    shutil.copytree(source_root, staged_root, dirs_exist_ok=True, symlinks=True)
                    self.progress.emit(45)
                else:
                    cache_dir = Path.home() / ".cache/enginex-stems-gui-installer"
                    cache_dir.mkdir(parents=True, exist_ok=True)
                    package = resolve_latest_enginex_linux_package(self.log.emit)
                    archive_path = cache_dir / package["name"]
                    self._download(archive_path, package)
                    engine_release_tag = package["tag"]
                    self.log.emit("Extracting EngineX installer package…")
                    safe_extract_tar(archive_path, staged_root)

                validate_archive_root(staged_root)
                self.progress.emit(55)
                self.log.emit("Adding the EngineX Stems GUI to the package's stems/ folder…")
                stems_dir = copy_gui_into_stems(
                    gui_source_dir, staged_root, self.destination, self.log.emit
                )
                if not (stems_dir / "run-home-worker.sh").is_file():
                    raise RuntimeError("The worker launcher is missing from stems/ after staging.")
                marker = staged_root / INSTALL_MARKER
                marker.write_text(
                    "product=EngineX-Stems-GUI\n"
                    f"install_dir={self.destination}\n"
                    f"enginex_os_release={engine_release_tag}\n",
                    encoding="utf-8",
                )
                self.progress.emit(65)

                self.log.emit(f"Installing to {self.destination}…")
                privileged_copy(staged_root, self.destination)
                self.progress.emit(90)
                self.log.emit("Creating the application-menu entry, desktop shortcut and SVG icon…")
                create_shortcuts(self.destination)
                self.progress.emit(100)

            self.completed.emit(
                True,
                "EngineX Stems GUI was installed successfully.\n\n"
                f"Application folder:\n{self.destination}\n\n"
                f"GUI script:\n{self.destination / 'stems' / 'enginex_stems_qt.py'}\n\n"
                f"Uninstaller:\n{self.destination / 'stems' / 'uninstall-enginex-stems.sh'}\n\n"
                "You can launch EngineX Stems from your application menu or desktop. "
                "The uninstaller removes the complete installation folder, its shortcuts, icon and GUI Python environment.",
            )
        except Exception as exc:
            self.completed.emit(False, str(exc))


class InstallerWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle(APP_TITLE)
        self.setMinimumSize(760, 620)
        self.resize(820, 700)
        self.worker: InstallWorker | None = None

        central = QWidget()
        self.setCentralWidget(central)
        layout = QVBoxLayout(central)
        layout.setContentsMargins(22, 20, 22, 20)
        layout.setSpacing(14)

        title = QLabel("EngineX Stems")
        font = title.font()
        font.setPointSize(font.pointSize() + 8)
        font.setBold(True)
        title.setFont(font)
        subtitle = QLabel("Install the EngineX-OS worker package and add the Stems GUI.")
        subtitle.setWordWrap(True)
        layout.addWidget(title)
        layout.addWidget(subtitle)

        source_group = QGroupBox("1. Existing EngineX installer / worker package (optional)")
        source_layout = QGridLayout(source_group)
        self.source_edit = QLineEdit()
        self.source_edit.setPlaceholderText(
            "Leave empty to download the official EngineX-OS package automatically"
        )
        source_browse = QPushButton("Browse…")
        source_browse.clicked.connect(self.browse_source)
        source_layout.addWidget(QLabel("Extracted package folder"), 0, 0)
        source_layout.addWidget(self.source_edit, 0, 1)
        source_layout.addWidget(source_browse, 0, 2)
        hint = QLabel(
            "Select the extracted package root (with enginex-installer and stems/), "
            "or select its stems/ folder inside that package. If left empty, it downloads the official package."
        )
        hint.setWordWrap(True)
        hint.setStyleSheet("color: palette(mid);")
        source_layout.addWidget(hint, 1, 0, 1, 3)
        layout.addWidget(source_group)

        dest_group = QGroupBox("2. Installation destination")
        dest_layout = QGridLayout(dest_group)
        self.destination_edit = QLineEdit(DEFAULT_DESTINATION)
        dest_browse = QPushButton("Browse…")
        dest_browse.clicked.connect(self.browse_destination)
        dest_layout.addWidget(QLabel("Install folder"), 0, 0)
        dest_layout.addWidget(self.destination_edit, 0, 1)
        dest_layout.addWidget(dest_browse, 0, 2)
        dest_hint = QLabel(
            "Default: /opt/enginex-stems-gui. Choose an empty folder or an existing EngineX Stems GUI installation. "
            "The uninstaller removes this entire dedicated folder, including the EngineX package and worker scripts."
        )
        dest_hint.setWordWrap(True)
        dest_hint.setStyleSheet("color: palette(mid);")
        dest_layout.addWidget(dest_hint, 1, 0, 1, 3)
        layout.addWidget(dest_group)

        info = QLabel(
            "The GUI program and complete uninstaller are bundled with this installer. The official worker scripts already inside the EngineX package are preserved. "
            "The uninstaller removes the complete dedicated installation folder, including the EngineX package and worker scripts."
        )
        info.setWordWrap(True)
        layout.addWidget(info)

        self.progress = QProgressBar()
        self.progress.setRange(0, 100)
        self.progress.setValue(0)
        layout.addWidget(self.progress)
        self.log = QPlainTextEdit()
        self.log.setReadOnly(True)
        self.log.setPlaceholderText("Installation messages will appear here…")
        layout.addWidget(self.log, 1)

        buttons = QHBoxLayout()
        buttons.addStretch(1)
        self.install_button = QPushButton("Install EngineX Stems")
        self.install_button.setDefault(True)
        self.install_button.clicked.connect(self.install)
        self.close_button = QPushButton("Close")
        self.close_button.clicked.connect(self.close)
        buttons.addWidget(self.install_button)
        buttons.addWidget(self.close_button)
        layout.addLayout(buttons)

    def browse_source(self):
        folder = QFileDialog.getExistingDirectory(
            self, "Select extracted EngineX installer package", str(Path.home())
        )
        if folder:
            self.source_edit.setText(folder)

    def browse_destination(self):
        folder = QFileDialog.getExistingDirectory(
            self, "Choose the parent folder for EngineX Stems", str(Path.home())
        )
        if folder:
            self.destination_edit.setText(str(Path(folder) / "enginex-stems-gui"))

    def install(self):
        destination = self.destination_edit.text().strip()
        if not destination:
            QMessageBox.warning(self, "Destination required", "Enter an installation folder.")
            return
        dest_path = Path(destination).expanduser()
        if dest_path.exists() and any(dest_path.iterdir()):
            if not is_managed_install(dest_path):
                QMessageBox.warning(
                    self,
                    "Destination is not empty",
                    f"The selected destination already contains files:\n{dest_path}\n\n"
                    "For safety, choose an empty folder or a previous EngineX Stems GUI installation. "
                    "The uninstaller removes the entire destination folder.",
                )
                return
            answer = QMessageBox.question(
                self,
                "Update existing installation?",
                f"An existing EngineX Stems GUI installation was found:\n{dest_path}\n\n"
                "Continue and update its files? The generated uninstaller will remove this entire folder.",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if answer != QMessageBox.StandardButton.Yes:
                return

        answer = QMessageBox.question(
            self,
            "Confirm installation",
            f"Install EngineX Stems GUI to:\n{dest_path}\n\n"
            + ("Use the existing EngineX package folder." if self.source_edit.text().strip()
               else "Download the latest stable official EngineX-OS Linux package and verify its SHA256SUMS.txt entry first.")
            + "\n\nContinue?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.Yes,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return

        self.install_button.setEnabled(False)
        self.close_button.setEnabled(False)
        self.progress.setValue(0)
        self.log.clear()
        self.worker = InstallWorker(
            self.source_edit.text(), destination, Path(__file__).resolve().parent
        )
        self.worker.progress.connect(self.progress.setValue)
        self.worker.log.connect(self.log.appendPlainText)
        self.worker.completed.connect(self.install_finished)
        self.worker.start()

    def install_finished(self, success: bool, message: str):
        self.install_button.setEnabled(True)
        self.close_button.setEnabled(True)
        if success:
            QMessageBox.information(self, "Installation complete", message)
        else:
            self.log.appendPlainText("ERROR: " + message)
            QMessageBox.critical(self, "Installation failed", message)


def main() -> int:
    app = QApplication(sys.argv)
    app.setApplicationName(APP_TITLE)
    app.setOrganizationName("EngineX")
    window = InstallerWindow()
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
