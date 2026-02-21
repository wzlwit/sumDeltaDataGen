from datetime import date
from typing import Optional

from PyQt6.QtWidgets import (
    QWidget,
    QVBoxLayout,
    QHBoxLayout,
    QGroupBox,
    QFormLayout,
    QDateEdit,
    QSpinBox,
    QDoubleSpinBox,
    QComboBox,
    QRadioButton,
    QButtonGroup,
    QListWidget,
    QListWidgetItem,
    QLabel,
    QSplitter,
)
from PyQt6.QtCore import pyqtSignal, Qt, QDate

from src.config.settings import Settings


class ConfigPanel(QWidget):
    """Panel for generation configuration settings."""

    # Signals
    config_changed = pyqtSignal()

    def __init__(self, settings: Settings, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.settings = settings
        self._partition_candidates: list[str] = []
        self._init_ui()
        self._load_from_settings()
        self._connect_signals()

    def _init_ui(self):
        """Initialize the user interface."""
        layout = QVBoxLayout(self)

        # Top section with date range and generation settings
        top_splitter = QSplitter(Qt.Orientation.Horizontal)

        # Date range group
        date_group = QGroupBox("Date Range")
        date_layout = QFormLayout(date_group)

        self.start_date_edit = QDateEdit()
        self.start_date_edit.setCalendarPopup(True)
        self.start_date_edit.setDisplayFormat("yyyy-MM-dd")

        self.end_date_edit = QDateEdit()
        self.end_date_edit.setCalendarPopup(True)
        self.end_date_edit.setDisplayFormat("yyyy-MM-dd")
        self.end_date_edit.setDate(QDate.currentDate())

        date_layout.addRow("Start Date:", self.start_date_edit)
        date_layout.addRow("End Date:", self.end_date_edit)

        top_splitter.addWidget(date_group)

        # Refresh settings group
        refresh_group = QGroupBox("Refresh Settings")
        refresh_layout = QFormLayout(refresh_group)

        self.days_spinbox = QSpinBox()
        self.days_spinbox.setRange(1, 365)
        self.days_spinbox.setValue(7)
        refresh_layout.addRow("Days to Refresh:", self.days_spinbox)

        # Day selection mode
        mode_widget = QWidget()
        mode_layout = QVBoxLayout(mode_widget)
        mode_layout.setContentsMargins(0, 0, 0, 0)

        self.mode_button_group = QButtonGroup(self)
        self.random_radio = QRadioButton("Random days (gap + random from last 6 months)")
        self.last_x_radio = QRadioButton("Last X days (most recent calendar days)")
        self.mode_button_group.addButton(self.random_radio, 0)
        self.mode_button_group.addButton(self.last_x_radio, 1)
        self.random_radio.setChecked(True)

        mode_layout.addWidget(self.random_radio)
        mode_layout.addWidget(self.last_x_radio)
        refresh_layout.addRow("Selection Mode:", mode_widget)

        top_splitter.addWidget(refresh_group)

        layout.addWidget(top_splitter)

        # Bottom section with generation params and partitions
        bottom_splitter = QSplitter(Qt.Orientation.Horizontal)

        # Generation parameters
        gen_group = QGroupBox("Generation Parameters")
        gen_layout = QFormLayout(gen_group)

        self.rows_combo = QComboBox()
        self.rows_combo.setEditable(True)
        self.rows_combo.addItems(["10", "20", "30", "40", "50"])
        self.rows_combo.setCurrentText("10")
        gen_layout.addRow("Rows per Interval:", self.rows_combo)

        self.multiplier_spinbox = QDoubleSpinBox()
        self.multiplier_spinbox.setRange(0.1, 10.0)
        self.multiplier_spinbox.setSingleStep(0.5)
        self.multiplier_spinbox.setDecimals(1)
        self.multiplier_spinbox.setValue(1.0)
        gen_layout.addRow("Measure Multiplier:", self.multiplier_spinbox)

        # Info labels
        info_label = QLabel(
            "• Rows per interval: Average rows generated per 15-min slot\n"
            "• Multiplier: Scale factor for max measure values"
        )
        info_label.setStyleSheet("color: gray; font-size: 11px;")
        gen_layout.addRow(info_label)

        bottom_splitter.addWidget(gen_group)

        # Partition columns
        partition_group = QGroupBox("Partition Columns")
        partition_layout = QVBoxLayout(partition_group)

        partition_info = QLabel("Select columns for Delta table partitioning:")
        partition_info.setStyleSheet("color: gray;")
        partition_layout.addWidget(partition_info)

        self.partition_list = QListWidget()
        self.partition_list.setSelectionMode(QListWidget.SelectionMode.MultiSelection)
        partition_layout.addWidget(self.partition_list)

        self.partition_preview = QLabel("Partition order: (none selected)")
        self.partition_preview.setStyleSheet("color: #4a90d9;")
        partition_layout.addWidget(self.partition_preview)

        bottom_splitter.addWidget(partition_group)

        layout.addWidget(bottom_splitter)

    def _connect_signals(self):
        """Connect internal signals."""
        self.start_date_edit.dateChanged.connect(self.config_changed.emit)
        self.end_date_edit.dateChanged.connect(self.config_changed.emit)
        self.days_spinbox.valueChanged.connect(self.config_changed.emit)
        self.mode_button_group.buttonClicked.connect(lambda: self.config_changed.emit())
        self.rows_combo.currentTextChanged.connect(self.config_changed.emit)
        self.multiplier_spinbox.valueChanged.connect(self.config_changed.emit)
        self.partition_list.itemSelectionChanged.connect(self._update_partition_preview)

    def _load_from_settings(self):
        """Load values from settings."""
        # Date range
        start = QDate.fromString(self.settings.start_date, "yyyy-MM-dd")
        if start.isValid():
            self.start_date_edit.setDate(start)
        else:
            self.start_date_edit.setDate(QDate(2024, 1, 1))

        if self.settings.end_date:
            end = QDate.fromString(self.settings.end_date, "yyyy-MM-dd")
            if end.isValid():
                self.end_date_edit.setDate(end)

        # Refresh settings
        self.days_spinbox.setValue(self.settings.days_to_refresh)

        if self.settings.day_selection_mode == "last_x":
            self.last_x_radio.setChecked(True)
        else:
            self.random_radio.setChecked(True)

        # Generation params
        self.rows_combo.setCurrentText(str(self.settings.rows_per_interval))
        self.multiplier_spinbox.setValue(self.settings.measure_multiplier)

    def set_partition_candidates(self, columns: list[str]):
        """Set available partition columns.

        Args:
            columns: List of column names that can be used for partitioning
        """
        self._partition_candidates = columns
        self.partition_list.clear()

        for col in columns:
            item = QListWidgetItem(col)
            self.partition_list.addItem(item)
            # Pre-select columns from settings
            if col in self.settings.partition_columns:
                item.setSelected(True)

        self._update_partition_preview()

    def _update_partition_preview(self):
        """Update the partition order preview label."""
        selected = self.get_partition_columns()
        if selected:
            self.partition_preview.setText(f"Partition order: {' / '.join(selected)}")
        else:
            self.partition_preview.setText("Partition order: (none selected)")
        self.config_changed.emit()

    def get_partition_columns(self) -> list[str]:
        """Get selected partition columns in order."""
        selected = []
        for i in range(self.partition_list.count()):
            item = self.partition_list.item(i)
            if item.isSelected():
                selected.append(item.text())
        return selected

    def get_start_date(self) -> date:
        """Get the start date."""
        qdate = self.start_date_edit.date()
        return date(qdate.year(), qdate.month(), qdate.day())

    def get_end_date(self) -> date:
        """Get the end date."""
        qdate = self.end_date_edit.date()
        return date(qdate.year(), qdate.month(), qdate.day())

    def get_days_to_refresh(self) -> int:
        """Get days to refresh value."""
        return self.days_spinbox.value()

    def get_day_selection_mode(self) -> str:
        """Get day selection mode ('random' or 'last_x')."""
        return "last_x" if self.last_x_radio.isChecked() else "random"

    def get_rows_per_interval(self) -> int:
        """Get rows per interval value."""
        return int(self.rows_combo.currentText())

    def get_measure_multiplier(self) -> float:
        """Get measure multiplier value."""
        return self.multiplier_spinbox.value()

    def save_to_settings(self) -> Settings:
        """Save current values to settings."""
        self.settings.start_date = self.start_date_edit.date().toString("yyyy-MM-dd")
        self.settings.end_date = self.end_date_edit.date().toString("yyyy-MM-dd")
        self.settings.days_to_refresh = self.days_spinbox.value()
        self.settings.day_selection_mode = self.get_day_selection_mode()
        self.settings.rows_per_interval = self.get_rows_per_interval()
        self.settings.measure_multiplier = self.multiplier_spinbox.value()
        self.settings.partition_columns = self.get_partition_columns()
        return self.settings
