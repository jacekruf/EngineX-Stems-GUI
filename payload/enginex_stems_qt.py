#!/usr/bin/env python3
"""Cross-platform Qt GUI for EngineX Stems on Linux and Windows."""
# SPDX-License-Identifier: GPL-3.0-or-later
from __future__ import annotations

import os
import re
import shlex
import shutil
import subprocess
import sys
from pathlib import Path

from PySide6.QtCore import Qt, QProcess, QProcessEnvironment, QTimer
from PySide6.QtGui import QIcon, QFontDatabase
from PySide6.QtWidgets import (
    QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout, QGridLayout,
    QGroupBox, QLabel, QComboBox, QLineEdit, QPushButton, QCheckBox,
    QProgressBar, QPlainTextEdit, QFileDialog, QMessageBox, QSplitter,
)

APP_DIR = Path(__file__).resolve().parent
IS_WINDOWS = os.name == "nt"
WORKER = APP_DIR / ("run-home-worker.ps1" if IS_WINDOWS else "run-home-worker.sh")
DRIVE_SCRIPT = APP_DIR / "drive_stems.py"
POWERSHELL = shutil.which("powershell.exe") or shutil.which("powershell")


def windows_worker_arguments(args: list[str]) -> list[str]:
    """Translate the GUI's platform-neutral CLI args to the upstream PS1 interface."""
    translated: list[str] = []
    mapping = {
        "--drive": "-Drive",
        "--join": "-Join",
        "--engine": "-Engine",
        "--quality": "-Quality",
        "--part": "-Part",
        "--playlists": "-Playlists",
        "--list": "-List",
        "--better": "-Better",
        "--high-quality": "-HighQuality",
    }
    value_switches = {"--drive", "--join", "--engine", "--quality", "--part", "--playlists"}
    index = 0
    while index < len(args):
        item = args[index]
        option = mapping.get(item)
        if option is None:
            raise ValueError(f"Unsupported worker option: {item}")
        translated.append(option)
        if item in value_switches:
            if index + 1 >= len(args):
                raise ValueError(f"Missing value for {item}")
            translated.append(args[index + 1])
            index += 1
        index += 1
    return translated


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("EngineX Stems")
        self.setMinimumSize(780, 720)
        self.resize(940, 850)
        self.setWindowIcon(QIcon(str(APP_DIR / "icons" / ("enginex-stems.ico" if IS_WINDOWS and (APP_DIR / "icons" / "enginex-stems.ico").is_file() else "enginex-stems.svg"))))

        self.process = QProcess(self)
        self.process.setWorkingDirectory(str(APP_DIR))
        self.process.setProcessChannelMode(QProcess.ProcessChannelMode.MergedChannels)
        self.process.readyReadStandardOutput.connect(self.read_output)
        self.process.finished.connect(self.process_finished)
        self.process.errorOccurred.connect(self.process_error)

        self.total_files = 0
        self.current_index = 0
        self.current_track_active = False
        self.cancel_requested = False
        self.refresh_target_after_cancel = ""
        self.is_playlist_refresh = False
        self.is_playlist_listing = False

        central = QWidget()
        self.setCentralWidget(central)
        root = QVBoxLayout(central)
        root.setContentsMargins(18, 16, 18, 16)
        root.setSpacing(12)

        header = QLabel("EngineX Stems")
        header_font = header.font()
        header_font.setPointSize(header_font.pointSize() + 7)
        header_font.setBold(True)
        header.setFont(header_font)
        root.addWidget(header)

        settings = QGroupBox("Job settings")
        grid = QGridLayout(settings)
        grid.setHorizontalSpacing(12)
        grid.setVerticalSpacing(9)
        grid.setColumnStretch(1, 1)
        root.addWidget(settings)

        self.action = QComboBox()
        self.action.addItems(["Generate Stems", "List / analyze only", "Copy Stems from another drive"])
        self.action.currentIndexChanged.connect(self.update_mode)
        self.target = QLineEdit()
        self.target.setPlaceholderText("Select the folder containing your Engine DJ library")
        self.source = QLineEdit()
        self.source.setPlaceholderText("Select source drive for copying Stems")
        self.engine = QComboBox()
        self.engine.addItems(["Auto", "PyTorch"])
        self.quality = QComboBox()
        self.quality.addItems(["Standard", "High"])
        self.quality.currentIndexChanged.connect(self.update_mode)
        self.playlists = QLineEdit()
        self.playlists.setPlaceholderText("Blank = all playlists; e.g. 12,15")
        self.part = QComboBox()
        self.part.addItems([
            "Entire library (1/1)", "First half (1/2)", "First third (1/3)",
            "Second half (2/2)", "Second third (2/3)", "Final third (3/3)"
        ])
        self.better = QCheckBox("Also create High Stems for tracks that already have Stems")

        self.add_row(grid, 0, "Action", self.action)
        self.add_row(grid, 1, "Target Engine Library", self.path_widget(self.target, "Select target Engine Library"))
        self.add_row(grid, 2, "Source drive (Copy only)", self.path_widget(self.source, "Select source drive"))
        self.add_row(grid, 3, "Processing engine", self.engine)
        self.add_row(grid, 4, "Stems quality", self.quality)
        self.add_row(grid, 5, "Playlist IDs", self.playlists)
        self.add_row(grid, 6, "Processing part", self.part)
        grid.addWidget(self.better, 7, 1)
        root.addWidget(settings)

        action_row = QHBoxLayout()
        self.start_button = QPushButton("Generate Stems")
        self.start_button.clicked.connect(self.start_selected)
        self.list_button = QPushButton("List playlists")
        self.list_button.clicked.connect(self.list_playlists)
        self.cancel_button = QPushButton("Cancel")
        self.cancel_button.setIcon(QIcon.fromTheme("process-stop"))
        self.cancel_button.setEnabled(False)
        self.cancel_button.clicked.connect(self.cancel_worker)
        self.status = QLabel("Ready")
        self.status.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        action_row.addWidget(self.start_button)
        action_row.addWidget(self.list_button)
        action_row.addWidget(self.cancel_button)
        action_row.addStretch(1)
        action_row.addWidget(self.status)
        root.addLayout(action_row)

        log_group = QGroupBox("Progress and messages")
        log_layout = QVBoxLayout(log_group)
        self.log = QPlainTextEdit()
        self.log.setReadOnly(True)
        self.log.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        self.log.setMinimumHeight(220)
        log_layout.addWidget(self.log)
        root.addWidget(log_group, 1)

        progress_group = QGroupBox("Rendering progress")
        progress_layout = QVBoxLayout(progress_group)
        self.file_label = QLabel("Waiting for track…")
        self.file_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.file_label.setWordWrap(True)
        self.overall_label = QLabel("Overall: waiting for track count…")
        self.overall_bar = QProgressBar()
        self.overall_bar.setRange(0, 100)
        self.overall_bar.setValue(0)
        progress_layout.addWidget(self.file_label)
        progress_layout.addSpacing(3)
        progress_layout.addWidget(self.overall_label)
        progress_layout.addWidget(self.overall_bar)
        root.addWidget(progress_group)

        self.update_mode()
        self.append_log("Choose an action and select the drive containing your Engine DJ library.")
        self.append_log("This Qt version uses your desktop's native Qt/KDE style and window decorations.")

    @staticmethod
    def add_row(grid, row, label, widget):
        grid.addWidget(QLabel(label), row, 0)
        grid.addWidget(widget, row, 1)

    def path_widget(self, edit, title):
        holder = QWidget()
        row = QHBoxLayout(holder)
        row.setContentsMargins(0, 0, 0, 0)
        row.addWidget(edit, 1)
        browse = QPushButton("Browse…")
        browse.clicked.connect(lambda: self.browse(edit, title))
        row.addWidget(browse)
        return holder

    def browse(self, edit, title):
        folder = QFileDialog.getExistingDirectory(self, title, edit.text() or str(Path.home()))
        if folder:
            edit.setText(folder)

    def update_mode(self):
        action = self.action.currentIndex()
        generating = action == 0
        joining = action == 2
        for widget in (self.engine, self.quality, self.playlists, self.part):
            widget.setEnabled(generating)
        self.better.setEnabled(generating and self.quality.currentIndex() == 1)
        self.source.setEnabled(joining)
        self.start_button.setText("Copy Stems" if joining else "Analyze" if action == 1 else "Generate Stems")
        self.list_button.setEnabled(not joining)

    def validate_paths(self, kind):
        if not WORKER.is_file():
            worker_name = "run-home-worker.ps1" if IS_WINDOWS else "run-home-worker.sh"
            QMessageBox.critical(self, "Missing file", f"Could not find:\n{WORKER}\n\nPut this GUI beside {worker_name}.")
            return False
        if IS_WINDOWS and not POWERSHELL:
            QMessageBox.critical(self, "PowerShell not found", "Windows PowerShell 5.1 could not be found. Repair Windows PowerShell and try again.")
            return False
        if not DRIVE_SCRIPT.is_file():
            QMessageBox.critical(self, "Missing file", f"Could not find:\n{DRIVE_SCRIPT}")
            return False
        target = Path(self.target.text().strip()).expanduser()
        if not self.target.text().strip() or not target.is_dir():
            QMessageBox.warning(self, "Target required", "Choose an existing target folder containing the Engine DJ library.")
            return False
        if kind == "join":
            source = Path(self.source.text().strip()).expanduser()
            if not self.source.text().strip() or not source.is_dir():
                QMessageBox.warning(self, "Source required", "Choose an existing source drive folder.")
                return False
            if target.resolve() == source.resolve():
                QMessageBox.warning(self, "Invalid drives", "Source and target folders must be different.")
                return False
        return True

    def list_playlists(self):
        if self.validate_paths("list"):
            self.run_worker(["--drive", str(Path(self.target.text()).expanduser()), "--list"], "Reading playlists…")

    def start_selected(self):
        action = self.action.currentIndex()
        kind = ("generate", "list", "join")[action]
        if not self.validate_paths(kind):
            return
        target = str(Path(self.target.text()).expanduser())

        if kind == "list":
            args = ["--drive", target, "--list"]
            message = "Analyzing library…"
        elif kind == "join":
            source = str(Path(self.source.text()).expanduser())
            answer = QMessageBox.question(
                self, "Confirm Stems copy",
                f"Target:\n{target}\n\nSource:\n{source}\n\nCopy missing Stems to the target?"
            )
            if answer != QMessageBox.StandardButton.Yes:
                return
            args = ["--drive", target, "--join", source]
            message = "Copying Stems…"
        else:
            engine = {"Auto": "auto", "PyTorch": "torch"}[self.engine.currentText()]
            quality = self.quality.currentText().lower()
            parts = ["1/1", "1/2", "1/3", "2/2", "2/3", "3/3"]
            args = ["--drive", target, "--engine", engine, "--quality", quality,
                    "--part", parts[self.part.currentIndex()]]
            if quality == "high":
                args.append("--high-quality")
                if self.better.isChecked():
                    args.append("--better")
            ids = self.playlists.text().strip()
            if ids:
                if not re.fullmatch(r"\d+(?:[,;\s]+\d+)*", ids):
                    QMessageBox.warning(self, "Invalid playlist IDs", "Use numeric IDs separated by commas, semicolons or spaces.")
                    return
                args += ["--playlists", ",".join(re.split(r"[,;\s]+", ids))]
            summary = (
                f"Target: {target}\nEngine: {engine}\nQuality: {quality}\n"
                f"Better existing Stems: {self.better.isChecked() if quality == 'high' else False}\n"
                f"Playlists: {ids or 'ALL'}\nPart: {parts[self.part.currentIndex()]}"
            )
            if QMessageBox.question(self, "Confirm Stems job", summary + "\n\nStart processing?") != QMessageBox.StandardButton.Yes:
                return
            message = "Starting Stems generation…"
        self.run_worker(args, message)

    def reset_progress(self):
        self.total_files = 0
        self.current_index = 0
        self.current_track_active = False
        self.file_label.setText("Waiting for track…")
        self.overall_label.setText("Overall: waiting for track count…")
        self.overall_bar.setRange(0, 100)
        self.overall_bar.setValue(0)

    def run_worker(self, args, message):
        if self.process.state() != QProcess.ProcessState.NotRunning:
            QMessageBox.information(self, "Busy", "A job is already running.")
            return
        self.reset_progress()
        self.append_log("")
        self.append_log("=" * 64)
        self.append_log(message)
        self.cancel_requested = False
        self.is_playlist_listing = "--list" in args
        self.set_busy(True, message)
        if IS_WINDOWS:
            try:
                worker_args = windows_worker_arguments(args)
            except ValueError as exc:
                self.set_busy(False, "Error")
                QMessageBox.critical(self, "Invalid job options", str(exc))
                return
            command_args = ["-NoLogo", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(WORKER), *worker_args]
            self.append_log("Command: " + subprocess.list2cmdline([POWERSHELL, *command_args]))

            # Windows commonly runs without Developer Mode, so Hugging Face
            # falls back to ordinary file copies instead of symlinks. That is
            # supported; suppress only the informational cache warning. Apply
            # this to the PowerShell worker process so Python and its children
            # inherit it without requiring Administrator rights or system-wide
            # environment changes.
            worker_environment = QProcessEnvironment.systemEnvironment()
            worker_environment.insert("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")
            self.process.setProcessEnvironment(worker_environment)
            self.process.start(POWERSHELL, command_args)
        else:
            self.append_log("Command: bash run-home-worker.sh " + " ".join(shlex.quote(arg) for arg in args))
            # Run the worker in its own process group. This lets Cancel stop the
            # shell, Python worker, and any model-rendering child processes together.
            self.process.start("setsid", ["--wait", "bash", str(WORKER), *args])

    def cancel_worker(self):
        if self.process.state() == QProcess.ProcessState.NotRunning:
            return
        answer = QMessageBox.question(
            self,
            "Cancel Stems operation",
            "Stop the current operation now? The track currently being rendered may need to be started again.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return

        self.cancel_requested = True
        self.refresh_target_after_cancel = str(Path(self.target.text()).expanduser())
        self.cancel_button.setEnabled(False)
        self.status.setText("Cancelling…")
        self.append_log("\\nCancel requested. Stopping the worker and its child processes…")
        self.stop_worker_tree(force=False)
        # If a child ignores the first stop request, force-stop the full tree.
        QTimer.singleShot(4000, self.force_stop_worker)

    def force_stop_worker(self):
        if not self.cancel_requested or self.process.state() == QProcess.ProcessState.NotRunning:
            return
        self.stop_worker_tree(force=True)

    def stop_worker_tree(self, force: bool):
        if self.process.state() == QProcess.ProcessState.NotRunning:
            return
        if IS_WINDOWS:
            # taskkill /T includes powershell.exe, its Python child and any
            # model-rendering descendants; stopping only the PS host can orphan them.
            try:
                subprocess.run(
                    ["taskkill.exe", "/PID", str(int(self.process.processId())), "/T", "/F"],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    check=False,
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                )
            except (OSError, ValueError):
                self.process.kill() if force else self.process.terminate()
        else:
            try:
                os.killpg(int(self.process.processId()), 9 if force else 15)
            except (ProcessLookupError, PermissionError, ValueError):
                self.process.kill() if force else self.process.terminate()

    def read_output(self):
        data = bytes(self.process.readAllStandardOutput()).decode("utf-8", errors="replace")
        for line in data.splitlines():
            self.handle_worker_line(line)

    def handle_worker_line(self, line):
        match = re.search(r"\[(\d+)\s+of\s+(\d+)\]\s*(.*)", line)
        if match:
            index, total = int(match.group(1)), int(match.group(2))
            description = match.group(3).strip()
            self.total_files = max(self.total_files, total)
            self.current_index = index
            done = max(0, min(index - 1, self.total_files))
            # Show only the track name here; the overall bar below tracks
            # completed files across the selected job.
            self.file_label.setText(description or "Rendering track…")
            self.overall_bar.setRange(0, self.total_files)
            self.overall_bar.setValue(done)
            percent = int(done * 100 / self.total_files) if self.total_files else 0
            self.overall_label.setText(f"Overall: {done}/{self.total_files} files completed ({percent}%)")
        elif line.startswith("Ready:"):
            ready = re.search(r"Ready:\s*(\d+)\s+songs", line, re.IGNORECASE)
            if ready:
                self.total_files = max(self.total_files, int(ready.group(1)))
                self.overall_bar.setRange(0, max(1, self.total_files))
                self.overall_bar.setValue(self.total_files)
                self.overall_label.setText(f"Overall: {self.total_files}/{self.total_files} files completed (100%)")
            self.file_label.setText("All tracks rendered")
        self.append_log(line)

    def process_finished(self, exit_code, _exit_status):
        self.read_output()
        was_cancelled = self.cancel_requested
        was_playlist_refresh = self.is_playlist_refresh
        self.cancel_requested = False
        self.is_playlist_refresh = False

        if was_cancelled:
            # Clear partial render output and reset both progress bars.
            # Then refresh the playlist listing from the same target library.
            self.log.clear()
            self.reset_progress()
            self.append_log("Stems operation cancelled.")
            self.append_log("Refreshing playlists from the target drive …")
            self.set_busy(True, "Reloading playlists…")
            QTimer.singleShot(300, self.reload_playlists_after_cancel)
            return

        if was_playlist_refresh:
            if exit_code == 0:
                self.set_busy(False, "Playlists refreshed")
                self.append_log("Playlists refreshed successfully.")
            else:
                self.set_busy(False, "Playlist refresh failed")
                self.append_log(f"Playlist refresh failed (exit code {exit_code}).")
                QMessageBox.warning(
                    self, "Playlist refresh failed",
                    f"Could not refresh playlists (exit code {exit_code}). Check the log for details."
                )
            return

        if self.is_playlist_listing:
            self.is_playlist_listing = False
            if exit_code == 0:
                self.set_busy(False, "Playlists listed")
                self.append_log("Playlists listed successfully.")
            else:
                self.set_busy(False, "Playlist listing failed")
                self.append_log(f"Playlist listing failed (exit code {exit_code}).")
                QMessageBox.warning(
                    self, "Playlist listing failed",
                    f"Could not list playlists (exit code {exit_code}). Check the log for details."
                )
            return

        if exit_code == 0 and self.total_files:
            self.overall_bar.setRange(0, self.total_files)
            self.overall_bar.setValue(self.total_files)
            self.overall_label.setText(f"Overall: {self.total_files}/{self.total_files} files completed (100%)")
            self.file_label.setText("Finished")
        else:
            self.file_label.setText("Stopped")
        self.set_busy(False, "Completed" if exit_code == 0 else f"Finished with errors (exit code {exit_code})")
        self.append_log("\nFinished")
        if exit_code != 0:
            QMessageBox.warning(self, "Worker finished", f"The task returned exit code {exit_code}. Check the log for details.")

    def reload_playlists_after_cancel(self):
        target_text = self.refresh_target_after_cancel
        self.refresh_target_after_cancel = ""
        target = Path(target_text).expanduser() if target_text else None
        if target is None or not target.is_dir():
            self.set_busy(False, "Cancelled")
            self.append_log("Could not refresh playlists: the target library folder is unavailable.")
            return
        self.is_playlist_refresh = True
        self.run_worker(
            ["--drive", str(target), "--list"],
            "Reloading playlists…"
        )

    def process_error(self, _error):
        if self.process.state() == QProcess.ProcessState.NotRunning:
            self.set_busy(False, "Error")
            self.append_log("Could not start the worker process.")

    def set_busy(self, busy, text):
        self.start_button.setEnabled(not busy)
        self.list_button.setEnabled(not busy and self.action.currentIndex() != 2)
        self.cancel_button.setEnabled(busy)
        self.status.setText(text)

    def append_log(self, text):
        self.log.appendPlainText(text)
        cursor = self.log.textCursor()
        cursor.movePosition(cursor.MoveOperation.End)
        self.log.setTextCursor(cursor)


def main():
    app = QApplication(sys.argv)
    app.setApplicationName("EngineX Stems")
    app.setOrganizationName("EngineX")
    icon_file = APP_DIR / "icons" / ("enginex-stems.ico" if IS_WINDOWS and (APP_DIR / "icons" / "enginex-stems.ico").is_file() else "enginex-stems.svg")
    app.setWindowIcon(QIcon(str(icon_file)))
    # Let the operating system supply the native Qt theme and window decorations.
    window = MainWindow()
    window.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
