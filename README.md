# EngineX Stems GUI for Linux

A Qt 6 desktop application and graphical installer for managing Engine DJ Stems on Linux. The installer sets up the GUI, obtains the EngineX-OS worker package, and preserves the official worker scripts while adding the EngineX Stems interface.

**Supported desktop Linux families:** Debian/Ubuntu, Fedora/RHEL, and Arch/CachyOS. **Architecture:** x86_64 / amd64.

> This is a Linux-only project. ARM64 and 32-bit Linux are not included in this build.

## What it does

- **Generate Stems** for an Engine DJ library stored on a mounted drive.
- **List / analyze only** to inspect playlists and track counts before processing.
- **Copy Stems from another drive** to copy missing Stems to a target library.
- Choose the **Auto** or **PyTorch** processing engine.
- Choose **Standard** or **High** quality.
- Select playlist IDs, or leave the field empty to include all playlists.
- Split processing into the entire library, halves, or thirds.
- Optionally create High Stems for tracks that already have Stems.
- Follow the current track, overall completion percentage, and worker log.
- Cancel a running job; the GUI then refreshes the target library's playlist list.
- Install a desktop menu entry, desktop shortcut, and EngineX Stems icon.

The GUI is the desktop front end. Audio separation and library operations are performed by the EngineX-OS worker scripts.

## Screenshots

### 1. Start the graphical installer

Run the installer and choose an optional existing EngineX-OS package. Leave the package field empty to download the verified official package automatically.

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

During processing, the GUI displays the active track, overall file count and percentage, and worker output. The Cancel button can stop the operation.

![Stems generation progress](screenshots/08-rendering-progress.png)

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

4. The launcher detects the distribution family and installs the required system dependencies using `apt`, `dnf`/`dnf5`, or `pacman`.
5. It prepares the isolated PySide6 environment and opens the graphical installer.
6. In the GUI, either select an existing extracted EngineX-OS package or leave that field blank to download the official package automatically. Choose the installation destination and select **Install EngineX Stems**.
7. When installation completes, launch **EngineX Stems** from the application menu or desktop shortcut.

The installer uses administrator authorization only when needed to install system dependencies or copy files into a protected destination. For `/opt`, a working graphical Polkit agent is required; otherwise select a user-writable destination.

## EngineX-OS package and worker scripts

When no existing package is selected, the installer downloads EngineX-OS Linux x86_64 release **v5.4.0.5-r10** and verifies its SHA-256 digest before extraction:

```text
edf321af9ab48061d6422e56d4efd72dbe8f19c05d4bfaf4b25dddb1b3f78113
```

The official package is staged into the chosen installation directory. The GUI and launcher are added to its existing `stems/` folder; the official worker scripts are preserved and are not overwritten by this GUI package.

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

The uninstaller does **not** delete the original extracted package you selected as an installation source. Distribution packages installed through `apt`, `dnf`, or `pacman` are intentionally left installed because other software may use them.

## Project layout

```text
EngineX-Stems-GUI/
├── README.md
├── run-installer.sh
├── enginex_stems_installer_gui.py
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
    └── 08-rendering-progress.png
```

## Compatibility and testing status

The installer scripts have been syntax-checked, and the install / staging / complete-uninstall paths have been exercised with mocked integration tests. The current package has not yet been validated in a real desktop installation on every supported distribution. Testing on current Debian/Ubuntu, Fedora/RHEL, and Arch/CachyOS systems is recommended before treating all variants as fully verified.

## Upstream

The official EngineX-OS worker package is distributed by [Cd1s/EngineX-OS](https://github.com/Cd1s/EngineX-OS). This repository contains the EngineX Stems GUI and its Linux graphical installer, not a replacement implementation of the EngineX-OS audio-processing workers.
