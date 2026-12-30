# EngineX Stems GUI for Linux

<p align="center"><img src="payload/icons/enginex-stems.svg" width="150" alt="EngineX Stems logo"></p>

A Qt 6 desktop application and graphical installer for managing Engine DJ Stems on Linux. The installer detects the supported Linux distribution family, prepares the GUI runtime, downloads and verifies the official EngineX-OS worker package, and adds the EngineX Stems interface without overwriting the upstream worker scripts.

**Supported Linux families:** Debian/Ubuntu, Fedora/RHEL, and Arch/CachyOS (and compatible derivatives).  
**Architecture:** x86_64 / amd64.

> **Unofficial community project:** EngineX Stems GUI is independently developed and is not an official EngineX product. It is not affiliated with, endorsed by, or maintained by Cd1s or the EngineX-OS project. This repository is the place to report issues with this GUI and its Linux installer. For the upstream EngineX-OS worker itself, visit [Cd1s/EngineX-OS](https://github.com/Cd1s/EngineX-OS).

A separate native Windows application is available in the [EngineX-Stems-GUI-Windows repository](https://github.com/jacekruf/EngineX-Stems-GUI-Windows).

A native Apple Silicon macOS community preview is being developed in the [EngineX-Stems-GUI-macOS repository](https://github.com/jacekruf/EngineX-Stems-GUI-macOS).

## Download and install (recommended)

The easiest way to install EngineX Stems on Linux is using the prebuilt AppImage.

1. Open the [GitHub Releases page](https://github.com/jacekruf/EngineX-Stems-GUI/releases/latest).
2. Download `EngineX-Stems-Installer-x86_64.AppImage`.
3. Open a terminal in the download directory and run:

```bash
chmod +x EngineX-Stems-Installer-x86_64.AppImage
./EngineX-Stems-Installer-x86_64.AppImage
```

4. Follow the graphical installer instructions.

The AppImage includes the graphical installer and its Python/Qt runtime. It does not bundle the EngineX-OS worker package. The installer downloads the latest stable official Linux x86_64 package and verifies its SHA256 checksum before installation.

After installation, launch **EngineX Stems** from your desktop application menu or desktop shortcut.

Alternatively, users can install from the source repository using the `run-installer.sh` method described below.

## Features

- Generate Stems for an Engine DJ library on a mounted drive.
- List and analyse playlists before rendering.
- Copy existing Stems from another drive/library.
- Choose Auto or PyTorch processing, Standard or High quality, and a processing partition (whole library, halves, or thirds).
- Select specific playlists by their listed IDs, or leave the selection empty to process all playlists.
- Optionally create High Stems for tracks that already have Stems.
- View the current track, overall progress, and worker messages.
- Cancel a running operation; after cancellation, the GUI refreshes the target drive's playlist list.
- Install an application-menu entry, desktop shortcut, and EngineX Stems icon.
- Install a dedicated PySide6 GUI environment without modifying the distribution-managed system Python.
- Generate a complete uninstaller for the dedicated application installation.

The GUI is the desktop front end. Audio separation and library operations are performed by the official EngineX-OS worker scripts.

## Screenshots

### 1. Start the graphical installer

Run the installer and choose an optional existing EngineX-OS package. Leave the package field empty to download the latest stable verified official Linux package automatically.

![EngineX Stems installer window](screenshots/01-installer-start.png)

### 2. Confirm installation

Review the destination directory and confirm before the installer downloads or stages the EngineX-OS package.

![Installation confirmation dialog](screenshots/02-confirm-installation.png)

### 3. Installation complete

The installer reports the application location and the generated complete uninstaller location.

![Installation complete message](screenshots/03-installation-complete.png)

### 4. Main application window

Choose an action and select the folder containing the Engine DJ library.

![EngineX Stems main window](screenshots/04-main-window.png)

### 5. Available actions

The GUI provides Stems generation, playlist analysis, and copying Stems from another drive.

![EngineX Stems action menu](screenshots/05-action-options.png)

### 6. Playlist analysis

List playlists to inspect playlist IDs, track counts, and existing Stems before starting a job.

![Playlist analysis results](screenshots/06-playlist-analysis.png)

### 7. Confirm a Stems job

Review the target library, processing engine, quality, playlist selection, and processing partition before starting.

![Stems job confirmation](screenshots/07-confirm-stems-job.png)

### 8. Rendering progress

During processing, the main window displays worker activity in **Progress and messages**, together with the current track and overall file count and percentage in **Rendering progress**. The Cancel button can stop the operation.

![Stems generation progress](screenshots/08-rendering-progress.png)

### 9. Detailed live progress

Open **Show detailed progress** to follow the current operation in a separate window. It includes the processing stage, current track, elapsed time, model/device information where available, and a detailed live activity log.

![EngineX Stems detailed live progress window](screenshots/09-detailed-progress-window.png)

## Requirements

- Linux x86_64 / amd64.
- Debian/Ubuntu, Fedora/RHEL, or Arch/CachyOS (or a compatible derivative using `apt`, `dnf`/`dnf5`, or `pacman`).
- Python 3.10 or newer. The installer installs the distribution's Python packages if needed.
- Internet access for system dependencies, the GUI's PySide6 Essentials environment, and the official EngineX-OS package unless you select an existing extracted package.
- A graphical desktop session. Installing to a protected location such as `/opt` requires a working Polkit authentication agent; alternatively, choose a destination writable by your user.
- A mounted drive containing an Engine DJ library for application operations.

The GUI's PySide6 runtime is installed in a dedicated virtual environment under `${XDG_DATA_HOME:-$HOME/.local/share}/enginex-stems-gui/venv`. It does not install PySide6 into the distribution-managed system Python environment.

## Install

1. Download this repository using **Code → Download ZIP** and extract it.
2. Open a terminal in the extracted `EngineX-Stems-GUI` folder.
3. Run the installer as your normal desktop user (do **not** use `sudo` or log in as root):

   ```bash
   chmod +x run-installer.sh
   ./run-installer.sh
   ```

4. The launcher detects the distribution family and installs required system dependencies using `apt`, `dnf`/`dnf5`, or `pacman`.
5. It prepares the isolated PySide6 environment and opens the graphical installer.
6. In the GUI, either select an existing extracted EngineX-OS package or leave that field blank to download the latest stable package automatically. Choose the installation destination and select **Install EngineX Stems**.
7. When installation completes, launch **EngineX Stems** from the application menu or desktop shortcut.

The installer uses administrator authorization only when needed to install system dependencies or copy files into a protected destination. For `/opt`, a working graphical Polkit agent is required; otherwise select a user-writable destination.

## EngineX-OS package and automatic release detection

When no existing package is selected, the installer queries the GitHub latest stable release endpoint for [Cd1s/EngineX-OS](https://github.com/Cd1s/EngineX-OS/releases/latest). It selects the Linux x86_64 package, downloads that same release's `SHA256SUMS.txt`, finds the checksum for the exact package filename, and verifies the downloaded archive before extracting it. Draft and prerelease releases are not selected.

If GitHub's latest-release API cannot be reached, the installer can use the known-good r10 package and its pinned checksum as an offline fallback. If release metadata is available but the package asset or checksum is missing, ambiguous, or invalid, installation stops rather than installing an unverified package.

This allows future stable EngineX-OS releases to be picked up automatically without manually editing the package version and checksum in every GUI release. The official package is staged into the chosen installation directory. The GUI is added to its existing `stems/` folder; official worker scripts are preserved and are not overwritten by this GUI package.

## Use the application

1. Connect and mount the drive containing your Engine DJ library.
2. Open **EngineX Stems**.
3. Select the target Engine DJ library folder.
4. Choose **List / analyze only** to inspect playlists, **Generate Stems** to render, or **Copy Stems from another drive** to copy Stems from a source library.
5. For generation, select the processing engine, quality, playlist IDs (blank means all playlists), and processing part.
6. Review the confirmation dialog and start the job.
7. Follow the active track, progress percentage, and messages in the application window.

Make sure the correct target and source drives are selected before starting an operation. A track interrupted during rendering may have incomplete Stems and may need to be rendered again.

## Uninstall

The installer creates a complete uninstaller inside the installed package:

```bash
<installation-directory>/stems/uninstall-enginex-stems.sh
```

Run it as your normal user. It asks for confirmation before deleting the **entire dedicated installation directory**, including the copied EngineX-OS installer and worker scripts, the GUI, and the installation marker. It also removes the application's menu entry, desktop shortcut, user-installed icon, the GUI's PySide6 virtual environment, and the downloaded installer archive cache.

The uninstaller does **not** delete the original extracted package you selected as the installation source. Distribution packages installed through `apt`, `dnf`, or `pacman` are intentionally left installed because other applications may use them.

## Project layout

```text
EngineX-Stems-GUI/
├── README.md
├── LICENSE
├── run-installer.sh
├── enginex_stems_installer_gui.py
├── EngineX-Stems-Installer.spec
├── payload/
│   ├── enginex_stems_qt.py
│   ├── start-gui.sh
│   └── icons/
│       └── enginex-stems.svg
└── screenshots/
    ├── 01-installer-start.png
    ├── 02-confirm-installation.png
    ├── 03-installation-complete.png
    ├── 04-main-window.png
    ├── 05-action-options.png
    ├── 06-playlist-analysis.png
    ├── 07-confirm-stems-job.png
    ├── 08-rendering-progress.png
    └── 09-detailed-progress-window.png
```

## Compatibility and testing status

**EngineX-OS v5.4.0.6 tested successfully:** A fresh installation was completed on CachyOS x86_64 using the official Linux worker package. The GUI launched and operated correctly with the v5.4.0.6 worker.

The Linux installer scripts have also been syntax-checked, and the install, staging, and complete-uninstall paths have been exercised with mocked integration tests.

The real-world v5.4.0.6 test confirms operation on CachyOS. Testing on current Debian/Ubuntu and Fedora/RHEL distributions and other desktop environments is still encouraged.

## License

The EngineX Stems GUI project files in this repository—including the GUI source, Linux installer, scripts, documentation, and project screenshots—are licensed under **GNU General Public License v3.0 or any later version (GPL-3.0-or-later)**. See [LICENSE](LICENSE) for the full licence text. Contributions to this repository are offered under the same licence unless explicitly stated otherwise.

The EngineX-OS worker package is downloaded from its upstream project at installation time and remains subject to its own upstream licence and notices. This repository does not relicense that separate upstream package.

## Related projects and upstream

- **Windows GUI:** [jacekruf/EngineX-Stems-GUI-Windows](https://github.com/jacekruf/EngineX-Stems-GUI-Windows)
- **macOS GUI (Apple Silicon community preview):** [jacekruf/EngineX-Stems-GUI-macOS](https://github.com/jacekruf/EngineX-Stems-GUI-macOS)
- **EngineX-OS upstream:** [Cd1s/EngineX-OS](https://github.com/Cd1s/EngineX-OS)

This repository contains the independently developed EngineX Stems GUI and its Linux graphical installer, not an official EngineX application or a replacement implementation of the EngineX-OS audio-processing workers. The upstream worker package is obtained from the EngineX-OS release page during installation and remains subject to its own licence and notices.
