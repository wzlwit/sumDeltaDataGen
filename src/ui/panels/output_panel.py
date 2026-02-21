import time
from pathlib import Path
from typing import Optional
from datetime import datetime

from PyQt6.QtWidgets import (
    QWidget,
    QVBoxLayout,
    QHBoxLayout,
    QGroupBox,
    QRadioButton,
    QButtonGroup,
    QLineEdit,
    QPushButton,
    QLabel,
    QComboBox,
    QFileDialog,
    QFormLayout,
    QTextEdit,
    QSplitter,
)
from PyQt6.QtCore import pyqtSignal, Qt

from src.config.settings import Settings


class OutputPanel(QWidget):
    """Panel for output configuration and generation."""

    # Signals
    generate_requested = pyqtSignal()

    def __init__(self, settings: Settings, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.settings = settings
        self._selected_table: str = ""
        self._rows_per_interval: int = 10
        self._operation_start_time: Optional[float] = None
        self._operation_name: str = ""
        self._init_ui()
        self._load_from_settings()
        self._connect_signals()

    def _init_ui(self):
        """Initialize the user interface."""
        layout = QVBoxLayout(self)

        splitter = QSplitter(Qt.Orientation.Vertical)

        # Top section - output configuration
        config_widget = QWidget()
        config_layout = QVBoxLayout(config_widget)

        # Output type selection
        type_group = QGroupBox("Output Destination")
        type_layout = QHBoxLayout(type_group)

        self.output_button_group = QButtonGroup(self)
        self.local_radio = QRadioButton("Local Folder")
        self.adls_radio = QRadioButton("Azure Data Lake (ADLS)")
        self.output_button_group.addButton(self.local_radio, 0)
        self.output_button_group.addButton(self.adls_radio, 1)

        type_layout.addWidget(self.local_radio)
        type_layout.addWidget(self.adls_radio)
        type_layout.addStretch()
        config_layout.addWidget(type_group)

        # Path configuration
        path_group = QGroupBox("Output Path")
        path_layout = QHBoxLayout(path_group)

        self.path_input = QLineEdit()
        self.path_input.setPlaceholderText("Enter output path...")
        self.browse_button = QPushButton("Browse...")
        self.browse_button.setMaximumWidth(100)

        path_layout.addWidget(self.path_input)
        path_layout.addWidget(self.browse_button)
        config_layout.addWidget(path_group)

        # Authentication (for ADLS output)
        self.auth_group = QGroupBox("Output Authentication")
        auth_layout = QFormLayout(self.auth_group)

        self.auth_method_combo = QComboBox()
        self.auth_method_combo.addItems([
            "Default Credential (Azure CLI)",
            "Account Key",
            "SAS Token",
        ])

        self.account_name_input = QLineEdit()
        self.account_name_input.setPlaceholderText("Storage account name")

        self.account_key_input = QLineEdit()
        self.account_key_input.setPlaceholderText("Account key")
        self.account_key_input.setEchoMode(QLineEdit.EchoMode.Password)

        self.sas_token_input = QLineEdit()
        self.sas_token_input.setPlaceholderText("SAS token")
        self.sas_token_input.setEchoMode(QLineEdit.EchoMode.Password)

        auth_layout.addRow("Method:", self.auth_method_combo)
        auth_layout.addRow("Account Name:", self.account_name_input)
        auth_layout.addRow("Account Key:", self.account_key_input)
        auth_layout.addRow("SAS Token:", self.sas_token_input)

        config_layout.addWidget(self.auth_group)

        # Output table name preview
        name_group = QGroupBox("Output Table")
        name_layout = QVBoxLayout(name_group)

        self.table_name_label = QLabel("sum_<table>_15m_<avgRows>")
        self.table_name_label.setStyleSheet(
            "font-family: monospace; font-size: 14px; color: #4a90d9; padding: 5px;"
        )
        name_layout.addWidget(self.table_name_label)

        config_layout.addWidget(name_group)

        # Generate button
        button_layout = QHBoxLayout()
        self.generate_button = QPushButton("Generate Data")
        self.generate_button.setMinimumHeight(40)
        self.generate_button.setStyleSheet(
            "QPushButton { background-color: #4a90d9; color: white; font-weight: bold; }"
            "QPushButton:hover { background-color: #357abd; }"
            "QPushButton:disabled { background-color: #cccccc; }"
        )
        button_layout.addStretch()
        button_layout.addWidget(self.generate_button)
        button_layout.addStretch()
        config_layout.addLayout(button_layout)

        splitter.addWidget(config_widget)

        # Bottom section - logs
        logs_group = QGroupBox("Logs")
        logs_layout = QVBoxLayout(logs_group)

        self.log_text = QTextEdit()
        self.log_text.setReadOnly(True)
        self.log_text.setStyleSheet(
            "font-family: monospace; font-size: 12px; background-color: #1e1e1e; color: #d4d4d4;"
        )
        logs_layout.addWidget(self.log_text)

        # Log controls
        log_controls = QHBoxLayout()
        self.clear_logs_button = QPushButton("Clear Logs")
        log_controls.addStretch()
        log_controls.addWidget(self.clear_logs_button)
        logs_layout.addLayout(log_controls)

        splitter.addWidget(logs_group)

        # Set splitter proportions
        splitter.setSizes([350, 250])

        layout.addWidget(splitter)

        # Initial visibility
        self._update_auth_visibility()

    def _connect_signals(self):
        """Connect internal signals."""
        self.output_button_group.buttonClicked.connect(self._on_output_type_changed)
        self.browse_button.clicked.connect(self._on_browse_clicked)
        self.generate_button.clicked.connect(self.generate_requested.emit)
        self.auth_method_combo.currentIndexChanged.connect(self._update_auth_fields)
        self.clear_logs_button.clicked.connect(self.clear_logs)

    def _on_output_type_changed(self):
        """Handle output type radio button change."""
        self._update_auth_visibility()

    def _update_auth_visibility(self):
        """Show/hide auth section based on output type."""
        is_adls = self.adls_radio.isChecked()
        self.auth_group.setVisible(is_adls)
        self.browse_button.setEnabled(not is_adls)

    def _update_auth_fields(self):
        """Show/hide auth fields based on selected method."""
        method = self.auth_method_combo.currentIndex()
        self.account_key_input.setVisible(method == 1)
        self.sas_token_input.setVisible(method == 2)
        self.account_name_input.setVisible(method in (1, 2))

    def _on_browse_clicked(self):
        """Open folder browser dialog."""
        folder = QFileDialog.getExistingDirectory(
            self,
            "Select Output Folder",
            self.path_input.text() or str(Path.home()),
        )
        if folder:
            self.path_input.setText(folder)

    def _load_from_settings(self):
        """Load values from settings."""
        if self.settings.output_type == "adls":
            self.adls_radio.setChecked(True)
        else:
            self.local_radio.setChecked(True)

        self.path_input.setText(self.settings.output_path)

        # Auth settings
        method_map = {
            "none": 0,
            "default_credential": 0,
            "account_key": 1,
            "sas_token": 2,
        }
        self.auth_method_combo.setCurrentIndex(
            method_map.get(self.settings.output_auth_method, 0)
        )
        self.account_name_input.setText(self.settings.output_account_name)
        self.account_key_input.setText(self.settings.output_account_key)
        self.sas_token_input.setText(self.settings.output_sas_token)

        self._update_auth_visibility()
        self._update_auth_fields()

    def update_table_name_preview(self, table_name: str, rows_per_interval: int):
        """Update the output table name preview.

        Args:
            table_name: Selected sum table name
            rows_per_interval: Average rows per interval
        """
        self._selected_table = table_name
        self._rows_per_interval = rows_per_interval

        if table_name:
            # Extract stem from sum_xxx -> xxx
            stem = table_name
            if stem.startswith("sum_"):
                stem = stem[4:]

            output_name = f"sum_{stem}_15m_{rows_per_interval}"
            self.table_name_label.setText(output_name)
        else:
            self.table_name_label.setText("sum_<table>_15m_<avgRows>")

    def get_output_table_name(self) -> str:
        """Get the generated output table name."""
        return self.table_name_label.text()

    def start_operation(self, operation_name: str) -> None:
        """Start timing an operation.

        Args:
            operation_name: Name of the operation being timed
        """
        self._operation_start_time = time.time()
        self._operation_name = operation_name
        self.log(f"Started: {operation_name}", "info")

    def end_operation(self, success: bool = True) -> None:
        """End timing the current operation and log elapsed time.

        Args:
            success: Whether operation completed successfully
        """
        if self._operation_start_time is None:
            return

        elapsed = time.time() - self._operation_start_time
        elapsed_str = self._format_elapsed(elapsed)
        level = "success" if success else "error"
        status = "Completed" if success else "Failed"

        self.log(
            f"{status}: {self._operation_name} (took {elapsed_str})",
            level
        )

        self._operation_start_time = None
        self._operation_name = ""

    def _format_elapsed(self, seconds: float) -> str:
        """Format elapsed time as HH:MM:SS, MM:SS, or Xs.

        Args:
            seconds: Elapsed seconds

        Returns:
            Formatted time string
        """
        total_sec = int(seconds)
        hours = total_sec // 3600
        minutes = (total_sec % 3600) // 60
        secs = total_sec % 60

        if hours > 0:
            return f"{hours}h {minutes:02d}m {secs:02d}s"
        elif minutes > 0:
            return f"{minutes}m {secs:02d}s"
        else:
            return f"{secs}s"

    def log(self, message: str, level: str = "info", show_elapsed: bool = False):
        """Add a log message.

        Args:
            message: Log message
            level: Log level (info, warning, error, success)
            show_elapsed: If True, show elapsed time since operation start
        """
        timestamp = datetime.now().strftime("%H:%M:%S")

        color_map = {
            "info": "#d4d4d4",
            "warning": "#ffa500",
            "error": "#ff6b6b",
            "success": "#50c878",
        }
        color = color_map.get(level, "#d4d4d4")

        # Add elapsed time if requested and operation is running
        elapsed_suffix = ""
        if show_elapsed and self._operation_start_time is not None:
            elapsed = time.time() - self._operation_start_time
            elapsed_str = self._format_elapsed(elapsed)
            elapsed_suffix = f' <span style="color: #888;">[+{elapsed_str}]</span>'

        html = f'<span style="color: gray;">[{timestamp}]</span> <span style="color: {color};">{message}</span>{elapsed_suffix}'
        self.log_text.append(html)

    def clear_logs(self):
        """Clear the log output."""
        self.log_text.clear()

    def set_generating(self, generating: bool):
        """Enable/disable controls during generation."""
        self.generate_button.setEnabled(not generating)
        self.path_input.setEnabled(not generating)
        self.browse_button.setEnabled(not generating and not self.adls_radio.isChecked())

        if generating:
            self.generate_button.setText("Generating...")
        else:
            self.generate_button.setText("Generate Data")

    def save_to_settings(self) -> Settings:
        """Save current values to settings."""
        self.settings.output_type = "adls" if self.adls_radio.isChecked() else "local"
        self.settings.output_path = self.path_input.text()

        method_idx = self.auth_method_combo.currentIndex()
        method_map = {0: "default_credential", 1: "account_key", 2: "sas_token"}
        self.settings.output_auth_method = method_map.get(method_idx, "none")

        self.settings.output_account_name = self.account_name_input.text()
        self.settings.output_account_key = self.account_key_input.text()
        self.settings.output_sas_token = self.sas_token_input.text()

        return self.settings

    def is_valid(self) -> tuple[bool, str]:
        """Validate output configuration.

        Returns:
            Tuple of (is_valid, error_message)
        """
        if not self.path_input.text():
            return False, "Output path is required"

        if not self._selected_table:
            return False, "No sum table selected"

        return True, ""
