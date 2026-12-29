#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later

"""Detailed live progress window for EngineX Stems."""

from __future__ import annotations

import time

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QDialog,
    QVBoxLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QProgressBar,
    QPlainTextEdit,
)


class ProgressDialog(QDialog):
    """Non-modal progress window that updates while hidden."""

    def __init__(self, parent=None):
        super().__init__(parent)

        self.setWindowTitle("EngineX Stems — Live progress")
        self.setMinimumSize(680, 500)
        self.resize(780, 620)

        self.started_at = None

        root = QVBoxLayout(self)
        root.setContentsMargins(16, 14, 16, 14)
        root.setSpacing(9)

        title = QLabel("Current operation")
        font = title.font()
        font.setPointSize(font.pointSize() + 3)
        font.setBold(True)
        title.setFont(font)
        root.addWidget(title)

        self.stage_label = QLabel("Waiting for a job…")
        stage_font = self.stage_label.font()
        stage_font.setBold(True)
        self.stage_label.setFont(stage_font)
        self.stage_label.setWordWrap(True)
        root.addWidget(self.stage_label)

        self.detail_label = QLabel(
            "Detailed worker activity will appear here."
        )
        self.detail_label.setWordWrap(True)
        root.addWidget(self.detail_label)

        self.track_label = QLabel("Current track: —")
        self.track_label.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse
        )
        self.track_label.setWordWrap(True)
        root.addWidget(self.track_label)

        progress_row = QHBoxLayout()

        self.track_progress = QProgressBar()
        self.track_progress.setRange(0, 100)
        self.track_progress.setValue(0)
        self.track_progress.setFormat("Current track: %p%")

        self.elapsed_label = QLabel("Elapsed: 00:00:00")
        self.elapsed_label.setAlignment(
            Qt.AlignmentFlag.AlignRight
            | Qt.AlignmentFlag.AlignVCenter
        )

        progress_row.addWidget(self.track_progress, 1)
        progress_row.addWidget(self.elapsed_label)
        root.addLayout(progress_row)

        self.log = QPlainTextEdit()
        self.log.setReadOnly(True)
        self.log.setLineWrapMode(
            QPlainTextEdit.LineWrapMode.WidgetWidth
        )
        self.log.setPlaceholderText(
            "Worker startup, model loading, decoding, "
            "separation and file-writing events will appear here."
        )
        root.addWidget(self.log, 1)

        footer = QHBoxLayout()

        self.note_label = QLabel(
            "The window can stay open while the job runs."
        )
        self.note_label.setWordWrap(True)

        self.hide_button = QPushButton("Hide window")
        self.hide_button.clicked.connect(self.hide)

        footer.addWidget(self.note_label, 1)
        footer.addWidget(self.hide_button)

        root.addLayout(footer)

        self.timer = QTimer(self)
        self.timer.setInterval(1000)
        self.timer.timeout.connect(self.update_elapsed)

    def begin(self, message: str):
        self.started_at = time.monotonic()

        self.log.clear()
        self.stage_label.setText(message)

        self.detail_label.setText(
            "Starting the EngineX worker and checking its "
            "processing environment."
        )

        self.track_label.setText(
            "Current track: waiting for track selection…"
        )

        self.track_progress.setRange(0, 0)
        self.elapsed_label.setText("Elapsed: 00:00:00")

        self.note_label.setText(
            "HTDemucs may use substantial CPU while processing audio."
        )

        self.timer.start()

    def set_activity(self, stage: str, detail: str):
        if stage:
            self.stage_label.setText(stage)

        if detail:
            self.detail_label.setText(detail)

    def set_track(self, title: str, percent=None):
        self.track_label.setText(
            "Current track: " + (title or "—")
        )

        if percent is None:
            self.track_progress.setRange(0, 0)
        else:
            self.track_progress.setRange(0, 100)
            self.track_progress.setValue(
                max(0, min(100, int(percent)))
            )

    def add_log(self, line: str):
        self.log.appendPlainText(str(line))
        self.log.ensureCursorVisible()

    def update_elapsed(self):
        if self.started_at is None:
            return

        seconds = max(
            0,
            int(time.monotonic() - self.started_at)
        )

        hours, remainder = divmod(seconds, 3600)
        minutes, seconds = divmod(remainder, 60)

        self.elapsed_label.setText(
            f"Elapsed: {hours:02d}:{minutes:02d}:{seconds:02d}"
        )

    def finish(self, success: bool, message: str):
        self.timer.stop()

        self.track_progress.setRange(0, 100)

        if success:
            self.track_progress.setValue(100)
            self.set_activity("Operation completed", message)
        else:
            self.set_activity("Operation stopped", message)

        self.note_label.setText(
            "The detailed log is retained here until the next job starts. "
            "Hide or close this window at any time."
        )
