#!/usr/bin/env python3
"""Cross-platform Qt GUI for EngineX Stems."""
# SPDX-License-Identifier: GPL-3.0-or-later

from __future__ import annotations

import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import time

from pathlib import Path

from PySide6.QtCore import Qt, QProcess, QProcessEnvironment, QTimer
from PySide6.QtGui import QIcon, QFontDatabase, QTextCursor

from PySide6.QtWidgets import (
    QApplication,
    QMainWindow,
    QDialog,
    QWidget,
    QVBoxLayout,
    QHBoxLayout,
    QGridLayout,
    QGroupBox,
    QLabel,
    QComboBox,
    QLineEdit,
    QPushButton,
    QCheckBox,
    QProgressBar,
    QPlainTextEdit,
    QFileDialog,
    QMessageBox,
)

from enginex_stems_progress_dialog import ProgressDialog


# ------------------------------------------------------------
# PATHS AND CONFIGURATION
# ------------------------------------------------------------

APP_DIR = Path(__file__).resolve().parent

IS_WINDOWS = os.name == "nt"

WORKER = APP_DIR / (
    "run-home-worker.ps1"
    if IS_WINDOWS
    else "run-home-worker.sh"
)

GUI_WORKER = APP_DIR / "run-home-worker-gui.sh"

PROGRESS_WORKER = (
    APP_DIR / "enginex_stems_progress_worker.py"
)

DRIVE_SCRIPT = APP_DIR / "drive_stems.py"

POWERSHELL = (
    shutil.which("powershell.exe")
    or shutil.which("powershell")
)

ACTIVITY_PREFIX = "ENGINEX_GUI_ACTIVITY "


def append_plain_text_following_tail(editor: QPlainTextEdit, text: str) -> None:
    """Follow new messages vertically without automatically scrolling right."""
    horizontal_bar = editor.horizontalScrollBar()
    horizontal_position = horizontal_bar.value()

    document = editor.document()
    cursor = QTextCursor(document)
    cursor.movePosition(QTextCursor.MoveOperation.End)

    if not document.isEmpty() or document.blockCount() > 1:
        cursor.insertBlock()

    cursor.insertText(str(text))

    editor.verticalScrollBar().setValue(
        editor.verticalScrollBar().maximum()
    )
    horizontal_bar.setValue(horizontal_position)

    # Qt may update scrollbar ranges after the document layout completes.
    QTimer.singleShot(
        0,
        lambda: (
            editor.verticalScrollBar().setValue(
                editor.verticalScrollBar().maximum()
            ),
            horizontal_bar.setValue(horizontal_position),
        ),
    )



# ------------------------------------------------------------
# WINDOWS ARGUMENT TRANSLATION
# ------------------------------------------------------------

def windows_worker_arguments(args: list[str]) -> list[str]:
    """Translate platform-neutral arguments to the Windows worker."""

    translated = []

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

    value_switches = {
        "--drive",
        "--join",
        "--engine",
        "--quality",
        "--part",
        "--playlists",
    }

    index = 0

    while index < len(args):

        item = args[index]

        option = mapping.get(item)

        if option is None:
            raise ValueError(
                f"Unsupported worker option: {item}"
            )

        translated.append(option)

        if item in value_switches:

            if index + 1 >= len(args):
                raise ValueError(
                    f"Missing value for {item}"
                )

            translated.append(args[index + 1])
            index += 1

        index += 1

    return translated


# ------------------------------------------------------------
# MAIN APPLICATION
# ------------------------------------------------------------

class MainWindow(QMainWindow):

    def __init__(self):

        super().__init__()

        self.setWindowTitle("EngineX Stems")

        self.setMinimumSize(780, 720)
        self.resize(940, 850)

        icon_file = (
            APP_DIR
            / "icons"
            / (
                "enginex-stems.ico"
                if IS_WINDOWS
                and (APP_DIR / "icons" / "enginex-stems.ico").is_file()
                else "enginex-stems.svg"
            )
        )

        self.setWindowIcon(QIcon(str(icon_file)))

        # ----------------------------------------------------
        # DETAILED PROGRESS WINDOW
        # ----------------------------------------------------

        self.progress_dialog = ProgressDialog(self)
        self.progress_dialog.hide()

        self.current_activity_stage = "Ready"

        self.last_worker_output_at = time.monotonic()

        self.last_device_description = ""

        self.cpu_inference = False

        self.last_idle_notice_at = 0.0

        self.activity_timer = QTimer(self)
        self.activity_timer.setInterval(1000)

        self.activity_timer.timeout.connect(
            self.update_idle_activity
        )

        self.activity_timer.start()

        # ----------------------------------------------------
        # WORKER PROCESS
        # ----------------------------------------------------

        self.process = QProcess(self)

        self.process.setWorkingDirectory(
            str(APP_DIR)
        )

        self.process.setProcessChannelMode(
            QProcess.ProcessChannelMode.MergedChannels
        )

        self.process.readyReadStandardOutput.connect(
            self.read_output
        )

        self.process.finished.connect(
            self.process_finished
        )

        self.process.errorOccurred.connect(
            self.process_error
        )

        # ----------------------------------------------------
        # JOB STATE
        # ----------------------------------------------------

        self.total_files = 0
        self.current_index = 0

        self.current_track_active = False

        self.cancel_requested = False

        self.refresh_target_after_cancel = ""

        self.is_playlist_refresh = False
        self.is_playlist_listing = False

        # ----------------------------------------------------
        # MAIN WINDOW LAYOUT
        # ----------------------------------------------------

        central = QWidget()

        self.setCentralWidget(central)

        root = QVBoxLayout(central)

        root.setContentsMargins(18, 16, 18, 16)
        root.setSpacing(12)

        header = QLabel("EngineX Stems")

        header_font = header.font()

        header_font.setPointSize(
            header_font.pointSize() + 7
        )

        header_font.setBold(True)

        header.setFont(header_font)

        root.addWidget(header)

        # ----------------------------------------------------
        # JOB SETTINGS
        # ----------------------------------------------------

        settings = QGroupBox("Job settings")

        grid = QGridLayout(settings)

        grid.setHorizontalSpacing(12)
        grid.setVerticalSpacing(9)

        grid.setColumnStretch(1, 1)

        self.action = QComboBox()

        self.action.addItems([
            "Generate Stems",
            "List / analyze only",
            "Copy Stems from another drive",
        ])

        self.action.currentIndexChanged.connect(
            self.update_mode
        )

        self.target = QLineEdit()

        self.target.setPlaceholderText(
            "Select the folder containing your Engine DJ library"
        )

        self.source = QLineEdit()

        self.source.setPlaceholderText(
            "Select source drive for copying Stems"
        )

        self.engine = QComboBox()

        self.engine.addItems([
            "Auto",
            "PyTorch",
        ])

        self.quality = QComboBox()

        self.quality.addItems([
            "Standard",
            "High",
        ])

        self.quality.currentIndexChanged.connect(
            self.update_mode
        )

        self.playlists = QLineEdit()

        self.playlists.setPlaceholderText(
            "Blank = all playlists; e.g. 12,15"
        )

        self.part = QComboBox()

        self.part.addItems([
            "Entire library (1/1)",
            "First half (1/2)",
            "First third (1/3)",
            "Second half (2/2)",
            "Second third (2/3)",
            "Final third (3/3)",
        ])

        self.better = QCheckBox(
            "Also create High Stems for tracks that already have Stems"
        )

        self.add_row(
            grid,
            0,
            "Action",
            self.action,
        )

        self.add_row(
            grid,
            1,
            "Target Engine Library",
            self.path_widget(
                self.target,
                "Select target Engine Library",
            ),
        )

        self.add_row(
            grid,
            2,
            "Source drive (Copy only)",
            self.path_widget(
                self.source,
                "Select source drive",
            ),
        )

        self.add_row(
            grid,
            3,
            "Processing engine",
            self.engine,
        )

        self.add_row(
            grid,
            4,
            "Stems quality",
            self.quality,
        )

        self.add_row(
            grid,
            5,
            "Playlist IDs",
            self.playlists,
        )

        self.add_row(
            grid,
            6,
            "Processing part",
            self.part,
        )

        grid.addWidget(
            self.better,
            7,
            1,
        )

        root.addWidget(settings)

        # ----------------------------------------------------
        # ACTION BUTTONS
        # ----------------------------------------------------

        action_row = QHBoxLayout()

        self.start_button = QPushButton(
            "Generate Stems"
        )

        self.start_button.clicked.connect(
            self.start_selected
        )

        self.list_button = QPushButton(
            "List playlists"
        )

        self.list_button.clicked.connect(
            self.list_playlists
        )

        self.cancel_button = QPushButton(
            "Cancel"
        )

        self.cancel_button.setIcon(
            QIcon.fromTheme("process-stop")
        )

        self.cancel_button.setEnabled(False)

        self.cancel_button.clicked.connect(
            self.cancel_worker
        )

        self.details_button = QPushButton(
            "Show detailed progress"
        )

        self.details_button.setEnabled(False)

        self.details_button.clicked.connect(
            self.show_progress_dialog
        )

        self.status = QLabel("Ready")

        self.status.setAlignment(
            Qt.AlignmentFlag.AlignRight
            | Qt.AlignmentFlag.AlignVCenter
        )

        action_row.addWidget(self.start_button)
        action_row.addWidget(self.list_button)
        action_row.addWidget(self.cancel_button)
        action_row.addWidget(self.details_button)

        action_row.addStretch(1)

        action_row.addWidget(self.status)

        root.addLayout(action_row)

        # ----------------------------------------------------
        # MAIN LOG
        # ----------------------------------------------------

        log_group = QGroupBox(
            "Progress and messages"
        )

        log_layout = QVBoxLayout(log_group)

        self.log = QPlainTextEdit()

        self.log.setReadOnly(True)

        self.log.setLineWrapMode(
            QPlainTextEdit.LineWrapMode.NoWrap
        )

        self.log.setMinimumHeight(220)

        log_layout.addWidget(self.log)

        root.addWidget(log_group, 1)

        # ----------------------------------------------------
        # RENDERING PROGRESS
        # ----------------------------------------------------

        progress_group = QGroupBox(
            "Rendering progress"
        )

        progress_layout = QVBoxLayout(
            progress_group
        )

        self.file_label = QLabel(
            "Waiting for track…"
        )

        self.file_label.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse
        )

        self.file_label.setWordWrap(True)

        self.overall_label = QLabel(
            "Overall: waiting for track count…"
        )

        self.overall_bar = QProgressBar()

        self.overall_bar.setRange(0, 100)
        self.overall_bar.setValue(0)

        progress_layout.addWidget(
            self.file_label
        )

        progress_layout.addSpacing(3)

        progress_layout.addWidget(
            self.overall_label
        )

        progress_layout.addWidget(
            self.overall_bar
        )

        root.addWidget(progress_group)

        self.update_mode()

        self.append_log(
            "Choose an action and select the drive containing your Engine DJ library."
        )

        self.append_log(
            "Detailed live progress is available through the Show detailed progress button."
        )

    # --------------------------------------------------------
    # GENERAL HELPERS
    # --------------------------------------------------------

    @staticmethod
    def add_row(grid, row, label, widget):

        grid.addWidget(
            QLabel(label),
            row,
            0,
        )

        grid.addWidget(
            widget,
            row,
            1,
        )

    def path_widget(self, edit, title):

        holder = QWidget()

        row = QHBoxLayout(holder)

        row.setContentsMargins(0, 0, 0, 0)

        row.addWidget(edit, 1)

        browse = QPushButton("Browse…")

        browse.clicked.connect(
            lambda: self.browse(edit, title)
        )

        row.addWidget(browse)

        return holder

    def browse(self, edit, title):

        folder = QFileDialog.getExistingDirectory(
            self,
            title,
            edit.text() or str(Path.home()),
        )

        if folder:
            edit.setText(folder)

    # --------------------------------------------------------
    # SHOW DETAILED PROGRESS
    # --------------------------------------------------------

    def show_progress_dialog(self):

        self.progress_dialog.show()

        self.progress_dialog.raise_()

        self.progress_dialog.activateWindow()

    # --------------------------------------------------------
    # MODE SETTINGS
    # --------------------------------------------------------

    def update_mode(self):

        action = self.action.currentIndex()

        generating = action == 0
        joining = action == 2

        for widget in (
            self.engine,
            self.quality,
            self.playlists,
            self.part,
        ):
            widget.setEnabled(generating)

        self.better.setEnabled(
            generating
            and self.quality.currentIndex() == 1
        )

        self.source.setEnabled(joining)

        self.start_button.setText(
            "Copy Stems"
            if joining
            else "Analyze"
            if action == 1
            else "Generate Stems"
        )

        self.list_button.setEnabled(
            not joining
        )

    # --------------------------------------------------------
    # VALIDATION
    # --------------------------------------------------------

    def validate_paths(self, kind):

        if not WORKER.is_file():

            worker_name = (
                "run-home-worker.ps1"
                if IS_WINDOWS
                else "run-home-worker.sh"
            )

            QMessageBox.critical(
                self,
                "Missing file",
                f"Could not find:\n{WORKER}\n\n"
                f"Put this GUI beside {worker_name}.",
            )

            return False

        if IS_WINDOWS and not POWERSHELL:

            QMessageBox.critical(
                self,
                "PowerShell not found",
                "Windows PowerShell 5.1 could not be found.",
            )

            return False

        if not DRIVE_SCRIPT.is_file():

            QMessageBox.critical(
                self,
                "Missing file",
                f"Could not find:\n{DRIVE_SCRIPT}",
            )

            return False

        target = Path(
            self.target.text().strip()
        ).expanduser()

        if (
            not self.target.text().strip()
            or not target.is_dir()
        ):

            QMessageBox.warning(
                self,
                "Target required",
                "Choose an existing target folder containing the Engine DJ library.",
            )

            return False

        if kind == "join":

            source = Path(
                self.source.text().strip()
            ).expanduser()

            if (
                not self.source.text().strip()
                or not source.is_dir()
            ):

                QMessageBox.warning(
                    self,
                    "Source required",
                    "Choose an existing source drive folder.",
                )

                return False

            if target.resolve() == source.resolve():

                QMessageBox.warning(
                    self,
                    "Invalid drives",
                    "Source and target folders must be different.",
                )

                return False

        return True

    # --------------------------------------------------------
    # PLAYLIST OPERATIONS
    # --------------------------------------------------------

    def list_playlists(self):

        if self.validate_paths("list"):

            self.run_worker(
                [
                    "--drive",
                    str(Path(self.target.text()).expanduser()),
                    "--list",
                ],
                "Reading playlists…",
            )

    # --------------------------------------------------------
    # START SELECTED JOB
    # --------------------------------------------------------

    def start_selected(self):

        action = self.action.currentIndex()

        kind = (
            "generate",
            "list",
            "join",
        )[action]

        if not self.validate_paths(kind):
            return

        target = str(
            Path(self.target.text()).expanduser()
        )

        if kind == "list":

            args = [
                "--drive",
                target,
                "--list",
            ]

            message = "Analyzing library…"

        elif kind == "join":

            source = str(
                Path(self.source.text()).expanduser()
            )

            answer = QMessageBox.question(
                self,
                "Confirm Stems copy",
                f"Target:\n{target}\n\n"
                f"Source:\n{source}\n\n"
                "Copy missing Stems to the target?",
            )

            if answer != QMessageBox.StandardButton.Yes:
                return

            args = [
                "--drive",
                target,
                "--join",
                source,
            ]

            message = "Copying Stems…"

        else:

            engine = {
                "Auto": "auto",
                "PyTorch": "torch",
            }[self.engine.currentText()]

            quality = self.quality.currentText().lower()

            parts = [
                "1/1",
                "1/2",
                "1/3",
                "2/2",
                "2/3",
                "3/3",
            ]

            args = [
                "--drive",
                target,
                "--engine",
                engine,
                "--quality",
                quality,
                "--part",
                parts[self.part.currentIndex()],
            ]

            if quality == "high":

                args.append("--high-quality")

                if self.better.isChecked():
                    args.append("--better")

            ids = self.playlists.text().strip()

            if ids:

                if not re.fullmatch(
                    r"\d+(?:[,;\s]+\d+)*",
                    ids,
                ):

                    QMessageBox.warning(
                        self,
                        "Invalid playlist IDs",
                        "Use numeric IDs separated by commas, semicolons or spaces.",
                    )

                    return

                args += [
                    "--playlists",
                    ",".join(
                        re.split(r"[,;\s]+", ids)
                    ),
                ]

            summary = (
                f"Target: {target}\n"
                f"Engine: {engine}\n"
                f"Quality: {quality}\n"
                f"Better existing Stems: "
                f"{self.better.isChecked() if quality == 'high' else False}\n"
                f"Playlists: {ids or 'ALL'}\n"
                f"Part: {parts[self.part.currentIndex()]}"
            )

            if QMessageBox.question(
                self,
                "Confirm Stems job",
                summary + "\n\nStart processing?",
            ) != QMessageBox.StandardButton.Yes:

                return

            message = "Starting Stems generation…"

        self.run_worker(args, message)

    # --------------------------------------------------------
    # RESET PROGRESS
    # --------------------------------------------------------

    def reset_progress(self):

        self.total_files = 0
        self.current_index = 0
        self.current_track_active = False

        self.file_label.setText(
            "Waiting for track…"
        )

        self.overall_label.setText(
            "Overall: waiting for track count…"
        )

        self.overall_bar.setRange(0, 100)
        self.overall_bar.setValue(0)

    # --------------------------------------------------------
    # RUN WORKER
    # --------------------------------------------------------

    def run_worker(self, args, message):

        if (
            self.process.state()
            != QProcess.ProcessState.NotRunning
        ):

            QMessageBox.information(
                self,
                "Busy",
                "A job is already running.",
            )

            return

        self.reset_progress()

        self.progress_dialog.begin(message)

        self.details_button.setEnabled(True)

        self.last_worker_output_at = time.monotonic()

        self.last_idle_notice_at = 0.0

        self.current_activity_stage = "startup"

        self.cpu_inference = False

        self.last_device_description = ""

        self.append_log("")
        self.append_log("=" * 64)
        self.append_log(message)

        self.cancel_requested = False

        self.is_playlist_listing = "--list" in args

        self.set_busy(True, message)

        worker_environment = (
            QProcessEnvironment.systemEnvironment()
        )

        # ----------------------------------------------------
        # WINDOWS
        # ----------------------------------------------------

        if IS_WINDOWS:

            try:

                worker_args = windows_worker_arguments(args)

            except ValueError as exc:

                self.set_busy(False, "Error")

                QMessageBox.critical(
                    self,
                    "Invalid job options",
                    str(exc),
                )

                return

            command_args = [
                "-NoLogo",
                "-NoProfile",
                "-ExecutionPolicy",
                "Bypass",
                "-File",
                str(WORKER),
                *worker_args,
            ]

            self.append_log(
                "Command: "
                + subprocess.list2cmdline(
                    [POWERSHELL, *command_args]
                )
            )

            worker_environment.insert(
                "HF_HUB_DISABLE_SYMLINKS_WARNING",
                "1",
            )

            self.process.setProcessEnvironment(
                worker_environment
            )

            self.process.start(
                POWERSHELL,
                command_args,
            )

        # ----------------------------------------------------
        # LINUX
        # ----------------------------------------------------

        else:

            # Use the telemetry launcher only when both the
            # generated launcher and telemetry worker exist.

            use_telemetry = (
                GUI_WORKER.is_file()
                and PROGRESS_WORKER.is_file()
            )

            worker_script = (
                GUI_WORKER
                if use_telemetry
                else WORKER
            )

            if use_telemetry:

                worker_environment.insert(
                    "ENGINEX_GUI_DRIVE_SCRIPT_NAME",
                    PROGRESS_WORKER.name,
                )

            self.process.setProcessEnvironment(
                worker_environment
            )

            self.append_log(
                "Command: bash "
                + str(worker_script)
                + " "
                + " ".join(
                    shlex.quote(str(arg))
                    for arg in args
                )
            )

            # Keep the worker in its own process group
            # so Cancel can stop all child processes.

            self.process.start(
                "setsid",
                [
                    "--wait",
                    "bash",
                    str(worker_script),
                    *args,
                ],
            )

    # --------------------------------------------------------
    # CANCEL WORKER
    # --------------------------------------------------------

    def cancel_worker(self):

        if (
            self.process.state()
            == QProcess.ProcessState.NotRunning
        ):
            return

        answer = QMessageBox.question(
            self,
            "Cancel Stems operation",
            "Stop the current operation now? "
            "The track currently being rendered may need to be started again.",
            QMessageBox.StandardButton.Yes
            | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )

        if answer != QMessageBox.StandardButton.Yes:
            return

        self.cancel_requested = True

        self.refresh_target_after_cancel = str(
            Path(self.target.text()).expanduser()
        )

        self.cancel_button.setEnabled(False)

        self.status.setText("Cancelling…")

        self.append_log(
            "Cancel requested. Stopping the worker and its child processes…"
        )

        self.stop_worker_tree(force=False)

        QTimer.singleShot(
            4000,
            self.force_stop_worker,
        )

    def force_stop_worker(self):

        if not self.cancel_requested:
            return

        if (
            self.process.state()
            == QProcess.ProcessState.NotRunning
        ):
            return

        self.stop_worker_tree(force=True)

    def stop_worker_tree(self, force: bool):

        if (
            self.process.state()
            == QProcess.ProcessState.NotRunning
        ):
            return

        if IS_WINDOWS:

            try:

                subprocess.run(
                    [
                        "taskkill.exe",
                        "/PID",
                        str(int(self.process.processId())),
                        "/T",
                        "/F",
                    ],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    check=False,
                    creationflags=getattr(
                        subprocess,
                        "CREATE_NO_WINDOW",
                        0,
                    ),
                )

            except (OSError, ValueError):

                if force:
                    self.process.kill()
                else:
                    self.process.terminate()

        else:

            try:

                os.killpg(
                    int(self.process.processId()),
                    9 if force else 15,
                )

            except (
                ProcessLookupError,
                PermissionError,
                ValueError,
            ):

                if force:
                    self.process.kill()
                else:
                    self.process.terminate()

    # --------------------------------------------------------
    # OPEN PROGRESS WINDOW
    # --------------------------------------------------------

    def read_output(self):

        data = bytes(
            self.process.readAllStandardOutput()
        ).decode(
            "utf-8",
            errors="replace",
        )

        for line in data.splitlines():
            self.handle_worker_line(line)

    # --------------------------------------------------------
    # IDLE ACTIVITY
    # --------------------------------------------------------

    def update_idle_activity(self):

        if (
            self.process.state()
            == QProcess.ProcessState.NotRunning
        ):
            return

        idle = (
            time.monotonic()
            - self.last_worker_output_at
        )

        if idle < 8:
            return

        if (
            time.monotonic()
            - self.last_idle_notice_at
            < 12
        ):
            return

        if self.current_activity_stage not in (
            "decode",
            "separation",
            "model",
        ):
            return

        if self.cpu_inference:

            note = (
                "No new audio chunk has completed yet. "
                "HTDemucs is running inference on the CPU. "
                "High CPU usage is expected while audio is being separated. "
                "The next update appears when another audio window finishes."
            )

        else:

            note = (
                "No new worker message has arrived yet. "
                "Audio decoding, model loading or neural inference can take time. "
                "The worker remains active while this stage runs."
            )

        self.progress_dialog.set_activity(
            self.progress_dialog.stage_label.text(),
            note,
        )

        self.last_idle_notice_at = time.monotonic()

    # --------------------------------------------------------
    # STRUCTURED WORKER EVENTS
    # --------------------------------------------------------

    def update_activity_event(self, event):

        name = event.get("event", "stage")

        stage = event.get("stage", "working")

        message = event.get(
            "message",
            "EngineX worker is running.",
        )

        self.current_activity_stage = stage

        self.last_worker_output_at = time.monotonic()

        self.last_idle_notice_at = 0.0

        stage_names = {
            "startup": "Starting EngineX worker",
            "library": "Scanning Engine DJ library",
            "planning": "Preparing track list",
            "model": "Preparing HTDemucs AI model",
            "decode": "Reading and decoding current audio track",
            "separation": "Separating audio with HTDemucs",
            "finalising": "Finalising separated audio",
            "saving": "Saving Stems to the library",
            "complete": "Track saved successfully",
            "error": "Processing error",
        }

        title = stage_names.get(
            stage,
            stage.replace("_", " ").capitalize(),
        )

        self.progress_dialog.set_activity(
            title,
            message,
        )

        # ----------------------------------------------------
        # PROCESSING DEVICE
        # ----------------------------------------------------

        device = str(event.get("device", ""))

        if name == "model_ready" and device:

            self.last_device_description = device

            self.cpu_inference = (
                device.lower().startswith("cpu")
            )

            self.progress_dialog.set_activity(
                title,
                message,
            )

        # ----------------------------------------------------
        # TRACK START
        # ----------------------------------------------------

        if name == "track_start":

            index = int(event.get("index") or 0)

            total = int(
                event.get("total")
                or self.total_files
                or 0
            )

            track_title = str(
                event.get("title")
                or "Unknown track"
            )

            if total:

                self.total_files = max(
                    self.total_files,
                    total,
                )

                self.current_index = index

                self.overall_bar.setRange(
                    0,
                    self.total_files,
                )

                done = max(0, index - 1)

                self.overall_bar.setValue(done)

                percent = int(
                    done * 100 / self.total_files
                )

                self.overall_label.setText(
                    f"Overall: {done}/{self.total_files} "
                    f"files completed ({percent}%)"
                )

            self.current_track_active = True

            self.file_label.setText(
                track_title
            )

            self.progress_dialog.set_track(
                track_title,
                0,
            )

        # ----------------------------------------------------
        # TRACK PROGRESS
        # ----------------------------------------------------

        elif name == "track_progress":

            track_title = str(
                event.get("title")
                or self.file_label.text()
            )

            self.file_label.setText(
                track_title
            )

            self.progress_dialog.set_track(
                track_title,
                event.get("percent"),
            )

        # ----------------------------------------------------
        # TRACK RENDERED
        # ----------------------------------------------------

        elif name in (
            "track_rendered",
            "saving",
        ):

            track_title = str(
                event.get("title")
                or self.file_label.text()
            )

            self.file_label.setText(
                track_title
            )

            if name == "track_rendered":

                self.progress_dialog.set_track(
                    track_title,
                    100,
                )

        # ----------------------------------------------------
        # TRACK FINISHED
        # ----------------------------------------------------

        elif name == "track_finished":

            index = int(
                event.get("index")
                or self.current_index
            )

            total = int(
                event.get("total")
                or self.total_files
            )

            if total:

                self.total_files = max(
                    self.total_files,
                    total,
                )

                done = min(
                    index,
                    self.total_files,
                )

                self.overall_bar.setRange(
                    0,
                    self.total_files,
                )

                self.overall_bar.setValue(
                    done
                )

                percent = int(
                    done * 100 / self.total_files
                )

                self.overall_label.setText(
                    f"Overall: {done}/{self.total_files} "
                    f"files completed ({percent}%)"
                )

            track_title = str(
                event.get("title")
                or "track"
            )

            self.current_track_active = False

            self.file_label.setText(
                "Saved: " + track_title
            )

            self.progress_dialog.set_track(
                track_title,
                100,
            )

        # ----------------------------------------------------
        # ADD ACTIVITY TO LOGS
        # ----------------------------------------------------

        timestamp = event.get(
            "time",
            time.strftime("%H:%M:%S"),
        )

        self.append_log(
            f"[{timestamp}] [{stage.upper()}] {message}"
        )

    # --------------------------------------------------------
    # WORKER OUTPUT PARSER
    # --------------------------------------------------------

    def handle_worker_line(self, line):

        self.last_worker_output_at = time.monotonic()

        # Structured telemetry event.

        if line.startswith(ACTIVITY_PREFIX):

            try:

                event = json.loads(
                    line[len(ACTIVITY_PREFIX):]
                )

                self.update_activity_event(event)

            except (
                ValueError,
                TypeError,
                AttributeError,
            ) as exc:

                self.append_log(
                    "[Activity message could not be parsed] "
                    + str(exc)
                )

                self.append_log(line)

            return

        # ----------------------------------------------------
        # STANDARD WORKER MESSAGES
        # ----------------------------------------------------

        lower = line.lower()

        if (
            "this is the first start: the stems model"
            in lower
        ):

            self.current_activity_stage = "model"

            self.progress_dialog.set_activity(
                "Preparing AI dependencies",
                line,
            )

        elif "htdemucs engine:" in lower:

            self.current_activity_stage = "model"

            self.progress_dialog.set_activity(
                "HTDemucs backend prepared",
                line,
            )

        elif line.startswith("Quality:"):

            self.current_activity_stage = "model"

            self.progress_dialog.set_activity(
                "Preparing HTDemucs model",
                "The drive worker is loading the selected model.",
            )

        elif (
            "without stems" in lower
            and "quality:" not in lower
        ):

            self.current_activity_stage = "planning"

            self.progress_dialog.set_activity(
                "Preparing track list",
                line,
            )

        # ----------------------------------------------------
        # TRACK COUNTER FALLBACK
        # ----------------------------------------------------

        match = re.search(
            r"\[(\d+)\s+of\s+(\d+)\]\s*(.*)",
            line,
        )

        if match:

            index = int(match.group(1))
            total = int(match.group(2))

            description = match.group(3).strip()

            self.total_files = max(
                self.total_files,
                total,
            )

            self.current_index = index

            done = max(
                0,
                min(index - 1, self.total_files),
            )

            self.file_label.setText(
                description or "Rendering track…"
            )

            self.overall_bar.setRange(
                0,
                self.total_files,
            )

            self.overall_bar.setValue(done)

            percent = int(
                done * 100 / self.total_files
            ) if self.total_files else 0

            self.overall_label.setText(
                f"Overall: {done}/{self.total_files} "
                f"files completed ({percent}%)"
            )

        elif line.startswith("Ready:"):

            ready = re.search(
                r"Ready:\s*(\d+)\s+songs",
                line,
                re.IGNORECASE,
            )

            if ready:

                self.total_files = max(
                    self.total_files,
                    int(ready.group(1)),
                )

                self.overall_bar.setRange(
                    0,
                    max(1, self.total_files),
                )

                self.overall_bar.setValue(
                    self.total_files
                )

                self.overall_label.setText(
                    f"Overall: {self.total_files}/"
                    f"{self.total_files} files completed (100%)"
                )

            self.file_label.setText(
                "All tracks rendered"
            )

        self.append_log(line)

    # --------------------------------------------------------
    # WORKER FINISHED
    # --------------------------------------------------------

    def process_finished(self, exit_code, _exit_status):

        self.read_output()

        was_cancelled = self.cancel_requested

        was_playlist_refresh = self.is_playlist_refresh

        self.cancel_requested = False

        self.is_playlist_refresh = False

        if was_cancelled:

            self.log.clear()

            self.reset_progress()

            self.append_log(
                "Stems operation cancelled."
            )

            self.append_log(
                "Refreshing playlists from the target drive…"
            )

            self.set_busy(
                True,
                "Reloading playlists…",
            )

            QTimer.singleShot(
                300,
                self.reload_playlists_after_cancel,
            )

            return

        if was_playlist_refresh:

            if exit_code == 0:

                self.set_busy(
                    False,
                    "Playlists refreshed",
                )

                self.append_log(
                    "Playlists refreshed successfully."
                )

            else:

                self.set_busy(
                    False,
                    "Playlist refresh failed",
                )

                self.append_log(
                    f"Playlist refresh failed (exit code {exit_code})."
                )

                QMessageBox.warning(
                    self,
                    "Playlist refresh failed",
                    "Could not refresh playlists. Check the log for details.",
                )

            return

        if self.is_playlist_listing:

            self.is_playlist_listing = False

            if exit_code == 0:

                self.set_busy(
                    False,
                    "Playlists listed",
                )

                self.append_log(
                    "Playlists listed successfully."
                )

            else:

                self.set_busy(
                    False,
                    "Playlist listing failed",
                )

                self.append_log(
                    f"Playlist listing failed (exit code {exit_code})."
                )

                QMessageBox.warning(
                    self,
                    "Playlist listing failed",
                    "Could not list playlists. Check the log for details.",
                )

            return

        if exit_code == 0 and self.total_files:

            self.overall_bar.setRange(
                0,
                self.total_files,
            )

            self.overall_bar.setValue(
                self.total_files
            )

            self.overall_label.setText(
                f"Overall: {self.total_files}/{self.total_files} "
                "files completed (100%)"
            )

            self.file_label.setText("Finished")

        else:

            self.file_label.setText("Stopped")

        self.set_busy(
            False,
            "Completed"
            if exit_code == 0
            else f"Finished with errors (exit code {exit_code})",
        )

        self.append_log("\nFinished")

        if exit_code != 0:

            QMessageBox.warning(
                self,
                "Worker finished",
                f"The task returned exit code {exit_code}. "
                "Check the log for details.",
            )

    # --------------------------------------------------------
    # REFRESH AFTER CANCELLATION
    # --------------------------------------------------------

    def reload_playlists_after_cancel(self):

        target_text = self.refresh_target_after_cancel

        self.refresh_target_after_cancel = ""

        target = (
            Path(target_text).expanduser()
            if target_text
            else None
        )

        if target is None or not target.is_dir():

            self.set_busy(
                False,
                "Cancelled",
            )

            self.append_log(
                "Could not refresh playlists: "
                "the target library folder is unavailable."
            )

            return

        self.is_playlist_refresh = True

        self.run_worker(
            [
                "--drive",
                str(target),
                "--list",
            ],
            "Reloading playlists…",
        )

    # --------------------------------------------------------
    # PROCESS ERRORS
    # --------------------------------------------------------

    def process_error(self, _error):

        if (
            self.process.state()
            == QProcess.ProcessState.NotRunning
        ):

            self.set_busy(
                False,
                "Error",
            )

            self.append_log(
                "Could not start the worker process. "
                "Check that setsid and bash are installed."
            )

    # --------------------------------------------------------
    # BUSY STATE
    # --------------------------------------------------------

    def set_busy(self, busy, text):

        self.start_button.setEnabled(
            not busy
        )

        self.list_button.setEnabled(
            not busy
            and self.action.currentIndex() != 2
        )

        self.cancel_button.setEnabled(busy)

        self.details_button.setEnabled(
            busy
            or self.progress_dialog.started_at is not None
        )

        self.status.setText(text)

        if (
            not busy
            and self.progress_dialog.started_at is not None
        ):

            success = text in (
                "Completed",
                "Playlists listed",
                "Playlists refreshed",
            )

            self.progress_dialog.finish(
                success,
                text,
            )

    # --------------------------------------------------------
    # LOGGING
    # --------------------------------------------------------

    def append_log(self, text):

        append_plain_text_following_tail(
            self.log,
            str(text),
        )

        self.progress_dialog.add_log(
            str(text)
        )


# ------------------------------------------------------------
# APPLICATION ENTRY POINT
# ------------------------------------------------------------

def main():

    app = QApplication(sys.argv)

    app.setApplicationName("EngineX Stems")

    app.setOrganizationName("EngineX")

    icon_file = (
        APP_DIR
        / "icons"
        / (
            "enginex-stems.ico"
            if IS_WINDOWS
            and (APP_DIR / "icons" / "enginex-stems.ico").is_file()
            else "enginex-stems.svg"
        )
    )

    app.setWindowIcon(
        QIcon(str(icon_file))
    )

    # Headless GUI construction test.

    if "--self-test" in sys.argv:

        required = [
            "enginex_stems_progress_dialog.py",
            "enginex_stems_progress_worker.py",
            "prepare_gui_worker.py",
        ]

        missing = [
            name
            for name in required
            if not (APP_DIR / name).is_file()
        ]

        if not (APP_DIR / "icons" / "enginex-stems.svg").is_file():
            missing.append("icons/enginex-stems.svg")

        if missing:

            print(
                "SELF_TEST_FAILED: missing resources: "
                + ", ".join(missing),
                file=sys.stderr,
            )

            return 1

        window = MainWindow()

        window.close()

        print(
            "SELF_TEST_OK: Main window and detailed progress window constructed."
        )

        return 0

    window = MainWindow()

    window.show()

    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
