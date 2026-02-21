from typing import Optional

from PyQt6.QtWidgets import (
    QWidget,
    QVBoxLayout,
    QHBoxLayout,
    QProgressBar,
    QLabel,
)
from PyQt6.QtCore import pyqtSignal


class ProgressWidget(QWidget):
    """Widget for displaying multi-stage progress."""

    def __init__(self, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self._init_ui()

    def _init_ui(self):
        """Initialize the user interface."""
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)

        # Stage label
        self.stage_label = QLabel("Ready")
        self.stage_label.setStyleSheet("font-weight: bold;")
        layout.addWidget(self.stage_label)

        # Progress bar
        self.progress_bar = QProgressBar()
        self.progress_bar.setMinimum(0)
        self.progress_bar.setMaximum(100)
        self.progress_bar.setValue(0)
        self.progress_bar.setTextVisible(True)
        layout.addWidget(self.progress_bar)

        # Detail label
        self.detail_label = QLabel("")
        self.detail_label.setStyleSheet("color: gray; font-size: 11px;")
        layout.addWidget(self.detail_label)

    def set_stage(self, stage_name: str, stage_num: int = 0, total_stages: int = 0):
        """Set the current stage.

        Args:
            stage_name: Name of the current stage
            stage_num: Current stage number (1-based)
            total_stages: Total number of stages
        """
        if total_stages > 0:
            self.stage_label.setText(f"Stage {stage_num}/{total_stages}: {stage_name}")
        else:
            self.stage_label.setText(stage_name)

    def set_progress(self, value: int, maximum: int = 100):
        """Set progress bar value.

        Args:
            value: Current progress value
            maximum: Maximum value (default 100)
        """
        self.progress_bar.setMaximum(maximum)
        self.progress_bar.setValue(value)

    def set_detail(self, detail: str):
        """Set detail message.

        Args:
            detail: Detail text to display
        """
        self.detail_label.setText(detail)

    def set_indeterminate(self, indeterminate: bool = True):
        """Set progress bar to indeterminate mode.

        Args:
            indeterminate: True for indeterminate, False for determinate
        """
        if indeterminate:
            self.progress_bar.setMaximum(0)
        else:
            self.progress_bar.setMaximum(100)

    def reset(self):
        """Reset to initial state."""
        self.stage_label.setText("Ready")
        self.progress_bar.setMaximum(100)
        self.progress_bar.setValue(0)
        self.detail_label.setText("")

    def complete(self, message: str = "Complete"):
        """Set to complete state.

        Args:
            message: Completion message
        """
        self.stage_label.setText(message)
        self.progress_bar.setMaximum(100)
        self.progress_bar.setValue(100)
        self.detail_label.setText("")

    def error(self, message: str):
        """Set to error state.

        Args:
            message: Error message
        """
        self.stage_label.setText("Error")
        self.stage_label.setStyleSheet("font-weight: bold; color: red;")
        self.detail_label.setText(message)
        self.detail_label.setStyleSheet("color: red; font-size: 11px;")
