from typing import Optional, Any

from PyQt6.QtWidgets import (
    QWidget,
    QVBoxLayout,
    QHBoxLayout,
    QGroupBox,
    QComboBox,
    QTableWidget,
    QTableWidgetItem,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QHeaderView,
    QSplitter,
    QCheckBox,
    QPushButton,
    QFileDialog,
    QDialog,
    QMenu,
)
from PyQt6.QtCore import pyqtSignal, Qt
from PyQt6.QtGui import QAction
from pathlib import Path

from src.config.settings import Settings
from src.storage.base import TableInfo
from src.services.schema_analyzer import TableSchema, ColumnRole


class TablePanel(QWidget):
    """Panel for selecting sum table and viewing schema."""

    # Signals
    table_selected = pyqtSignal(str)  # Emitted when a sum table is selected
    save_meta_requested = pyqtSignal(str)  # Emitted when Save Meta clicked (path)
    generate_dim_requested = pyqtSignal(str)  # Emitted when + button clicked (column name)
    link_dim_requested = pyqtSignal(str, str)  # Emitted when linking column to dim (column, dim_table)
    metadata_changed = pyqtSignal()  # Emitted when any metadata changes (checkboxes, etc.)
    load_sample_requested = pyqtSignal(str)  # Emitted when Load Sample clicked (table name)
    load_max_requested = pyqtSignal(str)  # Emitted when Load Max clicked (table name)

    def __init__(self, settings: Settings, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.settings = settings
        self._schemas: dict[str, TableSchema] = {}
        self._dim_tables: list[TableInfo] = []
        self._sum_tables: list[TableInfo] = []
        self._column_checkboxes: dict[str, QCheckBox] = {}  # Track column checkboxes
        self._column_dim_links: dict[str, str] = {}  # Track manual column-to-dim links
        self._sum_table_checkboxes: dict[str, QCheckBox] = {}  # Track sum table checkboxes
        self._selected_sum_table: str = ""  # Currently selected sum table
        self._excluded_columns_per_table: dict[str, list[str]] = {}  # Track excluded columns per sum table
        self._table_stats: dict = {}  # Reference to stats from main_window
        self._current_viewed_table: str = ""  # Currently viewed table (dim or sum)
        self._init_ui()

    def _init_ui(self):
        """Initialize the user interface."""
        layout = QVBoxLayout(self)
        self._viewing_dim_table = False  # Track if viewing dim or sum table

        # Top row with meta path input and Save Meta button
        btn_layout = QHBoxLayout()
        btn_layout.addWidget(QLabel("Meta Path:"))

        # Meta path input field
        self.meta_path_input = QLineEdit()
        self.meta_path_input.setPlaceholderText("Select folder to save metadata...")
        self.meta_path_input.setMinimumWidth(300)
        if self.settings.meta_folder_path:
            self.meta_path_input.setText(self.settings.meta_folder_path)
        btn_layout.addWidget(self.meta_path_input, stretch=1)

        # Browse button
        self.browse_meta_button = QPushButton("...")
        self.browse_meta_button.setMaximumWidth(30)
        self.browse_meta_button.clicked.connect(self._on_browse_meta_clicked)
        btn_layout.addWidget(self.browse_meta_button)

        # Open folder button
        self.open_folder_button = QPushButton("Open")
        self.open_folder_button.setMaximumWidth(50)
        self.open_folder_button.clicked.connect(self._on_open_folder_clicked)
        btn_layout.addWidget(self.open_folder_button)

        layout.addLayout(btn_layout)

        # Second row: Save Meta, filename preview, Open file
        filename_row = QHBoxLayout()
        filename_row.setContentsMargins(0, 0, 0, 0)  # Align with left edge

        # Save Meta button
        self.save_meta_button = QPushButton("Save Meta")
        self.save_meta_button.setEnabled(False)
        self.save_meta_button.clicked.connect(self._on_save_meta_clicked)
        filename_row.addWidget(self.save_meta_button)

        # Filename label
        self.filename_label = QLabel("")
        self.filename_label.setStyleSheet("color: gray; font-style: italic;")
        filename_row.addWidget(self.filename_label)

        # Open file button
        self.open_file_button = QPushButton("Open")
        self.open_file_button.setMaximumWidth(50)
        self.open_file_button.setEnabled(False)
        self.open_file_button.clicked.connect(self._on_open_file_clicked)
        filename_row.addWidget(self.open_file_button)

        filename_row.addStretch()
        layout.addLayout(filename_row)

        # Main horizontal splitter: left (tables) | right (schema)
        main_splitter = QSplitter(Qt.Orientation.Horizontal)

        # Left side: vertical splitter with Dim tables (top) and Sum tables (bottom)
        left_splitter = QSplitter(Qt.Orientation.Vertical)

        # Dim tables list (top)
        dim_group = QGroupBox("Dimension Tables")
        dim_layout = QVBoxLayout(dim_group)
        self.dim_list = QListWidget()
        self.dim_list.itemClicked.connect(self._on_dim_item_clicked)
        dim_layout.addWidget(self.dim_list)
        self.dim_count_label = QLabel("0 dimension tables")
        self.dim_count_label.setStyleSheet("color: gray;")
        dim_layout.addWidget(self.dim_count_label)
        left_splitter.addWidget(dim_group)

        # Sum tables list with checkboxes (bottom)
        sum_group = QGroupBox("Sum Tables")
        sum_layout = QVBoxLayout(sum_group)
        self.sum_list = QListWidget()
        self.sum_list.itemClicked.connect(self._on_sum_item_clicked)
        sum_layout.addWidget(self.sum_list)
        self.sum_count_label = QLabel("0 sum tables")
        self.sum_count_label.setStyleSheet("color: gray;")
        sum_layout.addWidget(self.sum_count_label)
        left_splitter.addWidget(sum_group)

        # Set left splitter proportions (dim, sum)
        left_splitter.setSizes([200, 300])

        main_splitter.addWidget(left_splitter)

        # Right side: Column schema and mappings
        schema_group = QGroupBox("Column Schema")
        schema_layout = QVBoxLayout(schema_group)

        self.schema_table = QTableWidget()
        self.schema_table.setColumnCount(6)
        self.schema_table.setHorizontalHeaderLabels(["Include", "Column", "Type", "Role", "FK", "Max"])
        self.schema_table.horizontalHeader().setSectionResizeMode(
            0, QHeaderView.ResizeMode.ResizeToContents
        )
        self.schema_table.horizontalHeader().setSectionResizeMode(
            1, QHeaderView.ResizeMode.Stretch
        )
        self.schema_table.horizontalHeader().setSectionResizeMode(
            2, QHeaderView.ResizeMode.ResizeToContents
        )
        self.schema_table.horizontalHeader().setSectionResizeMode(
            3, QHeaderView.ResizeMode.ResizeToContents
        )
        self.schema_table.horizontalHeader().setSectionResizeMode(
            4, QHeaderView.ResizeMode.ResizeToContents
        )
        self.schema_table.horizontalHeader().setSectionResizeMode(
            5, QHeaderView.ResizeMode.ResizeToContents
        )
        self.schema_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        schema_layout.addWidget(self.schema_table)

        # Buttons for loading data
        button_layout = QHBoxLayout()

        self.load_sample_btn = QPushButton("Load Sample Data")
        self.load_sample_btn.setEnabled(False)
        self.load_sample_btn.clicked.connect(self._on_load_sample_clicked)
        button_layout.addWidget(self.load_sample_btn)

        self.load_max_btn = QPushButton("Load Max Values")
        self.load_max_btn.setEnabled(False)
        self.load_max_btn.clicked.connect(self._on_load_max_clicked)
        button_layout.addWidget(self.load_max_btn)

        button_layout.addStretch()
        schema_layout.addLayout(button_layout)

        # Sample data section
        sample_label = QLabel("Sample Data (First 5 Rows)")
        sample_label.setStyleSheet("font-weight: bold; margin-top: 5px;")
        schema_layout.addWidget(sample_label)

        self.sample_table = QTableWidget()
        self.sample_table.setMaximumHeight(150)
        self.sample_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        schema_layout.addWidget(self.sample_table)

        main_splitter.addWidget(schema_group)

        # Set main splitter proportions (left tables, schema)
        main_splitter.setSizes([300, 650])

        layout.addWidget(main_splitter)

    def set_tables(
        self,
        dim_tables: list[TableInfo],
        sum_tables: list[TableInfo],
        schemas: dict[str, TableSchema],
    ):
        """Set available tables and schemas.

        Args:
            dim_tables: List of dimension table info
            sum_tables: List of sum table info
            schemas: Dict mapping table names to schemas
        """
        self._dim_tables = dim_tables
        self._sum_tables = sum_tables
        self._schemas = schemas

        # Update dim tables list
        self.dim_list.clear()
        for table in dim_tables:
            item = QListWidgetItem(table.name)
            item.setData(Qt.ItemDataRole.UserRole, table.name)
            self.dim_list.addItem(item)
        self.dim_count_label.setText(f"{len(dim_tables)} dimension tables")

        # Update sum tables list with checkboxes
        self.sum_list.clear()
        self._sum_table_checkboxes.clear()
        for table in sum_tables:
            item = QListWidgetItem()
            item.setData(Qt.ItemDataRole.UserRole, table.name)
            self.sum_list.addItem(item)

            # Create widget with checkbox and name
            item_widget = QWidget()
            item_layout = QHBoxLayout(item_widget)
            item_layout.setContentsMargins(4, 2, 4, 2)

            checkbox = QCheckBox()
            checkbox.setChecked(True)  # Default included
            checkbox.stateChanged.connect(lambda: self.metadata_changed.emit())
            self._sum_table_checkboxes[table.name] = checkbox
            item_layout.addWidget(checkbox)

            name_label = QLabel(table.name)
            name_label.setStyleSheet("padding-left: 4px;")
            item_layout.addWidget(name_label, stretch=1)

            self.sum_list.setItemWidget(item, item_widget)
        self.sum_count_label.setText(f"{len(sum_tables)} sum tables")

        # Enable Save Meta button
        self.save_meta_button.setEnabled(True)

        # Restore and trigger selection
        if self.settings.selected_sum_table and self.settings.selected_sum_table in [t.name for t in sum_tables]:
            self._selected_sum_table = self.settings.selected_sum_table
        elif sum_tables:
            self._selected_sum_table = sum_tables[0].name

        if self._selected_sum_table:
            self._on_table_selected(self._selected_sum_table)
            # Highlight the selected item
            for i in range(self.sum_list.count()):
                item = self.sum_list.item(i)
                if item.data(Qt.ItemDataRole.UserRole) == self._selected_sum_table:
                    self.sum_list.setCurrentItem(item)
                    break

    def _on_dim_item_clicked(self, item: QListWidgetItem):
        """Handle dim table list item click."""
        table_name = item.data(Qt.ItemDataRole.UserRole)
        if table_name:
            self._viewing_dim_table = True
            self._current_viewed_table = table_name
            self._update_schema_display(table_name)
            # Enable Load Sample, disable Load Max for dim tables
            self.load_sample_btn.setEnabled(True)
            self.load_max_btn.setEnabled(False)
            self.load_max_btn.setVisible(False)
            # Clear sample data
            self.sample_table.setRowCount(0)
            self.sample_table.setColumnCount(0)
            # Clear sum list selection
            self.sum_list.clearSelection()

    def _on_sum_item_clicked(self, item: QListWidgetItem):
        """Handle sum table list item click."""
        # Save current table's exclusions before switching
        if self._selected_sum_table and self._column_checkboxes:
            self._excluded_columns_per_table[self._selected_sum_table] = self.get_excluded_columns()

        table_name = item.data(Qt.ItemDataRole.UserRole)
        if table_name:
            self._viewing_dim_table = False
            self._selected_sum_table = table_name
            self._current_viewed_table = table_name
            self._on_table_selected(table_name)
            # Clear dim list selection
            self.dim_list.clearSelection()

    def _on_table_selected(self, table_name: str):
        """Handle sum table selection change."""
        if not table_name:
            return

        self._selected_sum_table = table_name
        self._current_viewed_table = table_name
        self._viewing_dim_table = False
        self.settings.selected_sum_table = table_name
        self._update_schema_display(table_name)

        # Enable load buttons and clear sample data
        self.load_sample_btn.setEnabled(True)
        self.load_max_btn.setEnabled(True)
        self.load_max_btn.setVisible(True)
        self.sample_table.setRowCount(0)
        self.sample_table.setColumnCount(0)

        self.table_selected.emit(table_name)

    def _on_load_sample_clicked(self):
        """Handle Load Sample Data button click."""
        if self._current_viewed_table:
            self.load_sample_requested.emit(self._current_viewed_table)

    def _on_load_max_clicked(self):
        """Handle Load Max Values button click."""
        if self._selected_sum_table:
            self.load_max_requested.emit(self._selected_sum_table)

    def _update_schema_display(self, table_name: str):
        """Update schema table for selected table (sum or dim)."""
        self._column_checkboxes.clear()
        schema = self._schemas.get(table_name)
        if not schema:
            self.schema_table.setRowCount(0)
            return

        # Check if viewing dim table - hide Include, FK, Max columns
        is_dim = self._viewing_dim_table or schema.table_type == "dim"
        self.schema_table.setColumnHidden(0, is_dim)  # Include
        self.schema_table.setColumnHidden(4, is_dim)  # FK
        self.schema_table.setColumnHidden(5, is_dim)  # Max

        # Check if table has data
        if not schema.has_data:
            self.schema_table.setRowCount(1)
            msg_item = QTableWidgetItem("(No Delta data - table folder is empty)")
            msg_item.setForeground(Qt.GlobalColor.gray)
            self.schema_table.setItem(0, 0, msg_item)
            self.schema_table.setItem(0, 1, QTableWidgetItem(""))
            self.schema_table.setItem(0, 2, QTableWidgetItem(""))
            self.schema_table.setItem(0, 3, QTableWidgetItem(""))
            self.schema_table.setItem(0, 4, QTableWidgetItem(""))
            self.schema_table.setItem(0, 5, QTableWidgetItem(""))
            return

        self.schema_table.setRowCount(len(schema.columns))

        # Get dim table names for checking (extract base name without dim_ prefix)
        dim_table_names = {t.name.lower() for t in self._dim_tables}
        dim_base_names = {
            name.replace("dim_", "").replace("dim-", "")
            for name in dim_table_names
        }

        role_colors = {
            ColumnRole.KEY: "#4a90d9",
            ColumnRole.DIM: "#50c878",
            ColumnRole.DATE: "#ffa500",
            ColumnRole.TIME: "#ff6b6b",
            ColumnRole.MEASURE: "#9b59b6",
            ColumnRole.UNKNOWN: "#888888",
        }

        for row, col in enumerate(schema.columns):
            # Include checkbox (default checked)
            checkbox = QCheckBox()
            checkbox.setChecked(True)
            checkbox.stateChanged.connect(lambda: self.metadata_changed.emit())
            self._column_checkboxes[col.name] = checkbox
            checkbox_widget = QWidget()
            checkbox_layout = QHBoxLayout(checkbox_widget)
            checkbox_layout.addWidget(checkbox)
            checkbox_layout.setAlignment(Qt.AlignmentFlag.AlignCenter)
            checkbox_layout.setContentsMargins(0, 0, 0, 0)
            self.schema_table.setCellWidget(row, 0, checkbox_widget)

            # Column name
            name_item = QTableWidgetItem(col.name)
            self.schema_table.setItem(row, 1, name_item)

            # Type
            type_item = QTableWidgetItem(col.dtype)
            self.schema_table.setItem(row, 2, type_item)

            # Check if column has FK link (for role override)
            col_lower = col.name.lower()
            col_base = col_lower
            for suffix in ("_id", "_key", "_code", "_fk"):
                if col_base.endswith(suffix):
                    col_base = col_base[:-len(suffix)]
                    break
            linked_dim = self._column_dim_links.get(col.name)
            has_fk = (
                linked_dim is not None
                or col_base in dim_base_names
                or any(col_lower in dim_name or dim_name in col_lower for dim_name in dim_table_names)
            )

            # Role with color (override to "dim" if has FK)
            display_role = "dim" if has_fk else col.role.value
            role_item = QTableWidgetItem(display_role)
            if has_fk:
                color = role_colors.get(ColumnRole.DIM, "#50c878")
            else:
                color = role_colors.get(col.role, "#888888")
            role_item.setForeground(Qt.GlobalColor.white)
            role_item.setBackground(Qt.GlobalColor.darkGray)
            self.schema_table.setItem(row, 3, role_item)

            # FK column - show "+" if column could be a FK but no matching dim table
            fk_cell_widget = QWidget()
            fk_layout = QHBoxLayout(fk_cell_widget)
            fk_layout.setContentsMargins(2, 2, 2, 2)

            if col.role in (ColumnRole.KEY, ColumnRole.DIM, ColumnRole.UNKNOWN):
                # Reuse has_fk and linked_dim computed above for role
                if has_fk:
                    if linked_dim:
                        # Find the key column in the linked dim table for tooltip
                        dim_schema = self._schemas.get(linked_dim)
                        key_col = None
                        if dim_schema:
                            for dc in dim_schema.columns:
                                if dc.role == ColumnRole.KEY:
                                    key_col = dc.name
                                    break
                            if not key_col and dim_schema.columns:
                                key_col = dim_schema.columns[0].name
                        fk_ref = f"{linked_dim}.{key_col}" if key_col else linked_dim
                        fk_label = QLabel("✓")
                        fk_label.setToolTip(f"FK: {fk_ref}")
                    else:
                        # Auto-matched dim table
                        matched_dim = None
                        for dim_name in dim_table_names:
                            if col_base in dim_name.replace("dim_", "").replace("dim-", "") or dim_name in col_lower:
                                matched_dim = dim_name
                                break
                        if matched_dim:
                            # Find the key column in the matched dim table
                            dim_schema = self._schemas.get(matched_dim)
                            key_col = None
                            if dim_schema:
                                for dc in dim_schema.columns:
                                    if dc.role == ColumnRole.KEY:
                                        key_col = dc.name
                                        break
                                if not key_col and dim_schema.columns:
                                    key_col = dim_schema.columns[0].name
                            fk_ref = f"{matched_dim}.{key_col}" if key_col else matched_dim
                            fk_label = QLabel("✓")
                            fk_label.setToolTip(f"FK: {fk_ref}")
                        else:
                            fk_label = QLabel("✓")
                    fk_label.setStyleSheet("color: green;")
                    fk_layout.addWidget(fk_label)
                else:
                    # No matching dim table - show menu button with options
                    add_btn = QPushButton("+")
                    add_btn.setMaximumWidth(30)
                    add_btn.setToolTip(f"Link or generate FK for {col.name}")

                    # Create menu with options
                    menu = QMenu(add_btn)

                    # Option 1: Generate new dim table
                    gen_action = QAction("Generate New Dim", menu)
                    gen_action.triggered.connect(lambda checked, c=col.name: self._on_generate_dim_clicked(c))
                    menu.addAction(gen_action)

                    # Option 2: Link to existing dim table (submenu)
                    if self._dim_tables:
                        link_menu = menu.addMenu("Link to Existing")
                        for dim_table in self._dim_tables:
                            link_action = QAction(dim_table.name, link_menu)
                            link_action.triggered.connect(
                                lambda checked, c=col.name, d=dim_table.name: self._on_link_dim_clicked(c, d)
                            )
                            link_menu.addAction(link_action)

                    add_btn.setMenu(menu)
                    fk_layout.addWidget(add_btn)
            else:
                # DATE, TIME, MEASURE columns don't need FK
                fk_layout.addWidget(QLabel("-"))

            fk_layout.setAlignment(Qt.AlignmentFlag.AlignCenter)
            self.schema_table.setCellWidget(row, 4, fk_cell_widget)

            # Max column (only for measure columns)
            if display_role == "measure":
                cached_stats = self._table_stats.get(table_name, {})
                if col.name in cached_stats:
                    max_val = cached_stats[col.name].get("max", "—")
                    max_item = QTableWidgetItem(str(max_val) if max_val != "—" else "—")
                else:
                    max_item = QTableWidgetItem("—")
            else:
                max_item = QTableWidgetItem("")
            self.schema_table.setItem(row, 5, max_item)

        # Restore excluded columns for this table
        excluded = self._excluded_columns_per_table.get(table_name, [])
        for col_name in excluded:
            if col_name in self._column_checkboxes:
                self._column_checkboxes[col_name].setChecked(False)

    def set_table_stats(self, table_stats: dict):
        """Set reference to table stats from main_window."""
        self._table_stats = table_stats

    def update_sample_data(self, sample_df: Any) -> None:
        """Update the sample data table with a DataFrame."""
        if sample_df is None or len(sample_df) == 0:
            self.sample_table.setRowCount(0)
            self.sample_table.setColumnCount(0)
            return

        self.sample_table.setRowCount(len(sample_df))
        self.sample_table.setColumnCount(len(sample_df.columns))
        self.sample_table.setHorizontalHeaderLabels(sample_df.columns)

        for row_idx in range(len(sample_df)):
            for col_idx, col_name in enumerate(sample_df.columns):
                value = sample_df[col_name][row_idx]
                self.sample_table.setItem(row_idx, col_idx, QTableWidgetItem(str(value)))

        self.sample_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)

    def update_max_value(self, col_name: str, max_val: Any) -> None:
        """Update the Max column in schema table for a specific column."""
        for row in range(self.schema_table.rowCount()):
            item = self.schema_table.item(row, 1)  # Column name is in column 1
            if item and item.text() == col_name:
                max_item = QTableWidgetItem(str(max_val) if max_val is not None else "—")
                self.schema_table.setItem(row, 5, max_item)
                break

    def get_selected_table(self) -> Optional[str]:
        """Get the currently selected sum table name."""
        return self._selected_sum_table or None

    def get_table_path(self, table_name: str) -> Optional[str]:
        """Get the path for a table (sum or dim) by name."""
        for t in self._sum_tables:
            if t.name == table_name:
                return t.path
        for t in self._dim_tables:
            if t.name == table_name:
                return t.path
        return None

    def get_included_sum_tables(self) -> list[str]:
        """Get list of sum table names that are checked for inclusion."""
        return [name for name, cb in self._sum_table_checkboxes.items() if cb.isChecked()]

    def get_selected_schema(self) -> Optional[TableSchema]:
        """Get the schema for the currently selected table."""
        table_name = self.get_selected_table()
        if table_name:
            return self._schemas.get(table_name)
        return None

    def get_measure_columns(self) -> list[str]:
        """Get measure column names for selected table."""
        schema = self.get_selected_schema()
        if schema:
            return schema.get_measure_columns()
        return []

    def get_partition_candidates(self) -> list[str]:
        """Get columns that can be used for partitioning."""
        schema = self.get_selected_schema()
        if not schema:
            return []

        # Keys, dims, and date columns are partition candidates
        candidates = []
        for col in schema.columns:
            if col.role in (ColumnRole.KEY, ColumnRole.DIM, ColumnRole.DATE):
                candidates.append(col.name)
        return candidates

    def save_to_settings(self) -> Settings:
        """Save current selection to settings."""
        self.settings.selected_sum_table = self._selected_sum_table
        return self.settings

    def get_display_roles(self, table_name: str) -> dict:
        """Get the display roles for all columns (with FK override applied).

        Returns dict mapping column name to display role string.
        """
        schema = self._schemas.get(table_name)
        if not schema:
            return {}

        # Same logic as _update_schema_display
        dim_table_names = {t.name.lower() for t in self._dim_tables}
        dim_base_names = {
            name.replace("dim_", "").replace("dim-", "")
            for name in dim_table_names
        }

        display_roles = {}
        for col in schema.columns:
            col_lower = col.name.lower()
            col_base = col_lower
            for suffix in ("_id", "_key", "_code", "_fk"):
                if col_base.endswith(suffix):
                    col_base = col_base[:-len(suffix)]
                    break
            linked_dim = self._column_dim_links.get(col.name)
            has_fk = (
                linked_dim is not None
                or col_base in dim_base_names
                or any(col_lower in dim_name or dim_name in col_lower for dim_name in dim_table_names)
            )
            display_roles[col.name] = "dim" if has_fk else col.role.value

        return display_roles

    def add_dim_table(self, table_info: TableInfo, schema_dict: Optional[dict] = None) -> None:
        """Add a new dim table to the list.

        Args:
            table_info: TableInfo for the new dim table
            schema_dict: Optional polars schema dict to create TableSchema
        """
        from src.services.schema_analyzer import TableSchema, ColumnInfo, ColumnRole

        # Add to internal list
        self._dim_tables.append(table_info)

        # Create schema if provided
        if schema_dict:
            columns = []
            for idx, (col_name, dtype) in enumerate(schema_dict.items()):
                columns.append(ColumnInfo(
                    name=col_name,
                    dtype=str(dtype),
                    role=ColumnRole.KEY if idx == 0 else ColumnRole.UNKNOWN
                ))
            self._schemas[table_info.name] = TableSchema(
                table_name=table_info.name,
                table_type="dim",
                columns=columns,
                has_data=True,
            )

        # Add to UI list
        item = QListWidgetItem(table_info.name)
        item.setData(Qt.ItemDataRole.UserRole, table_info.name)
        self.dim_list.addItem(item)
        self.dim_count_label.setText(f"{len(self._dim_tables)} dimension tables")

    def link_column_to_dim(self, column_name: str, dim_table: str):
        """Link a column to a dim table and refresh the schema display."""
        self._column_dim_links[column_name] = dim_table
        # Refresh schema display to show the link
        if self._selected_sum_table:
            self._update_schema_display(self._selected_sum_table)
        self.metadata_changed.emit()

    def _on_browse_meta_clicked(self):
        """Handle browse button click for meta path."""
        start_path = self.meta_path_input.text() or self.settings.meta_folder_path or str(Path.home())
        folder = QFileDialog.getExistingDirectory(
            self,
            "Select folder to save metadata",
            start_path,
        )
        if folder:
            self.meta_path_input.setText(folder)
            self.settings.meta_folder_path = folder

    def _on_save_meta_clicked(self):
        """Handle Save Meta button click."""
        folder = self.meta_path_input.text().strip()
        if not folder:
            # If no path, prompt to select
            self._on_browse_meta_clicked()
            folder = self.meta_path_input.text().strip()
            if not folder:
                return

        # Save the path and emit signal
        self.settings.meta_folder_path = folder
        self.save_meta_requested.emit(folder)

    def _on_open_folder_clicked(self):
        """Open the meta folder in file explorer."""
        import os
        import subprocess
        folder = self.meta_path_input.text().strip()
        if folder and os.path.isdir(folder):
            subprocess.Popen(f'explorer "{folder}"')

    def _on_open_file_clicked(self):
        """Open the meta file in default application."""
        import os
        import subprocess
        folder = self.meta_path_input.text().strip()
        filename = getattr(self, "_current_filename", "")
        if folder and filename:
            file_path = os.path.join(folder, filename)
            if os.path.isfile(file_path):
                subprocess.Popen(f'explorer "{file_path}"')

    def _on_generate_dim_clicked(self, column_name: str):
        """Handle + button click for generating dim table."""
        self.generate_dim_requested.emit(column_name)

    def _on_link_dim_clicked(self, column_name: str, dim_table: str):
        """Handle linking column to existing dim table."""
        self._column_dim_links[column_name] = dim_table
        self.link_dim_requested.emit(column_name, dim_table)
        # Refresh display to show the link
        table_name = self.get_selected_table()
        if table_name:
            self._update_schema_display(table_name)


    def get_included_columns(self) -> list[str]:
        """Get list of column names that are checked for inclusion."""
        return [name for name, cb in self._column_checkboxes.items() if cb.isChecked()]

    def get_excluded_columns(self) -> list[str]:
        """Get list of column names that are unchecked."""
        return [name for name, cb in self._column_checkboxes.items() if not cb.isChecked()]

    def _get_all_excluded_columns(self) -> dict[str, list[str]]:
        """Get all excluded columns per sum table."""
        # Start with stored exclusions
        result = self._excluded_columns_per_table.copy()
        # Update with current table's exclusions
        if self._selected_sum_table and self._column_checkboxes:
            result[self._selected_sum_table] = self.get_excluded_columns()
        return result

    def set_metadata_loaded(self, loaded: bool):
        """Enable/disable Save Meta button."""
        self.save_meta_button.setEnabled(loaded)

    def update_meta_path_display(self, path: str = None):
        """Update the meta path input display."""
        if path:
            self.meta_path_input.setText(path)
        elif self.settings.meta_folder_path:
            self.meta_path_input.setText(self.settings.meta_folder_path)

    def update_filename_preview(self, filename: str, timestamp: str = None):
        """Update the auto-generated filename preview.

        Args:
            filename: The filename to display
            timestamp: Optional timestamp to show in parentheses (e.g., "Saved: 12:34:56")
        """
        self._current_filename = filename
        if timestamp:
            self.filename_label.setText(f"→ {filename} ({timestamp})")
        else:
            self.filename_label.setText(f"→ {filename}")
        self.open_file_button.setEnabled(bool(filename))

    def _compute_schema_hash(self) -> str:
        """Compute a hash of schema structure for change detection."""
        import hashlib
        import json
        schema_data = {
            name: [{"name": c.name, "dtype": c.dtype, "role": c.role.value} for c in schema.columns]
            for name, schema in self._schemas.items()
        }
        schema_str = json.dumps(schema_data, sort_keys=True)
        return hashlib.md5(schema_str.encode()).hexdigest()[:8]

    def get_metadata_for_save(self) -> dict:
        """Get metadata in a format suitable for saving to JSON."""
        from datetime import datetime

        now = datetime.now().isoformat()
        schema_hash = self._compute_schema_hash()

        # Check if schema changed (version bump needed)
        if not hasattr(self, "_meta_version"):
            self._meta_version = 1
            self._created_at = now
            self._last_schema_hash = schema_hash
        elif hasattr(self, "_last_schema_hash") and self._last_schema_hash != schema_hash:
            self._meta_version += 1
            self._last_schema_hash = schema_hash

        # Ensure created_at is set (may be empty from old file)
        if not getattr(self, "_created_at", ""):
            self._created_at = now

        return {
            # Version tracking
            "meta_version": self._meta_version,
            "schema_hash": schema_hash,
            "created_at": self._created_at,
            "updated_at": now,
            # Table info
            "dim_tables": [
                {"name": t.name, "path": t.path, "table_type": t.table_type}
                for t in self._dim_tables
            ],
            "sum_tables": [
                {"name": t.name, "path": t.path, "table_type": t.table_type}
                for t in self._sum_tables
            ],
            "schemas": {
                name: {
                    "table_name": schema.table_name,
                    "table_type": schema.table_type,
                    "has_data": schema.has_data,
                    "columns": [
                        {"name": c.name, "dtype": c.dtype, "role": c.role.value}
                        for c in schema.columns
                    ],
                }
                for name, schema in self._schemas.items()
            },
            # FK mappings (column -> dim table)
            "column_dim_links": self._column_dim_links.copy(),
            # Which sum tables are included
            "included_sum_tables": self.get_included_sum_tables(),
            # Which columns are excluded (per sum table)
            "excluded_columns_per_table": self._get_all_excluded_columns(),
            # Currently selected sum table
            "selected_sum_table": self._selected_sum_table,
        }

    def load_metadata_from_dict(self, metadata: dict):
        """Load metadata from a dictionary (loaded from JSON)."""
        from src.services.schema_analyzer import TableSchema, ColumnInfo, ColumnRole

        # Parse dim tables
        dim_tables = [
            TableInfo(name=t["name"], path=t["path"], table_type=t["table_type"])
            for t in metadata.get("dim_tables", [])
        ]

        # Parse sum tables
        sum_tables = [
            TableInfo(name=t["name"], path=t["path"], table_type=t["table_type"])
            for t in metadata.get("sum_tables", [])
        ]

        # Parse schemas
        schemas = {}
        for name, schema_data in metadata.get("schemas", {}).items():
            columns = [
                ColumnInfo(
                    name=c["name"],
                    dtype=c["dtype"],
                    role=ColumnRole(c["role"]),
                )
                for c in schema_data.get("columns", [])
            ]
            schemas[name] = TableSchema(
                table_name=schema_data["table_name"],
                table_type=schema_data["table_type"],
                columns=columns,
                has_data=schema_data.get("has_data", True),
            )

        # Set the tables
        self.set_tables(dim_tables, sum_tables, schemas)

        # Restore FK mappings
        self._column_dim_links = metadata.get("column_dim_links", {})

        # Restore sum table checkbox states
        included_sum_tables = metadata.get("included_sum_tables", [])
        if included_sum_tables:
            for name, cb in self._sum_table_checkboxes.items():
                cb.setChecked(name in included_sum_tables)

        # Restore per-table excluded columns
        excluded_per_table = metadata.get("excluded_columns_per_table", {})
        # Also support legacy format
        if not excluded_per_table and metadata.get("excluded_columns"):
            # Old format: single list, apply to selected table
            selected = metadata.get("selected_sum_table", "")
            if selected:
                excluded_per_table = {selected: metadata.get("excluded_columns", [])}
        self._excluded_columns_per_table = excluded_per_table

        # Restore selected sum table
        saved_selection = metadata.get("selected_sum_table", "")
        if saved_selection and saved_selection in [t.name for t in sum_tables]:
            self._selected_sum_table = saved_selection
            self._on_table_selected(saved_selection)
            # Highlight the selected item
            for i in range(self.sum_list.count()):
                item = self.sum_list.item(i)
                if item and item.data(Qt.ItemDataRole.UserRole) == saved_selection:
                    self.sum_list.setCurrentItem(item)
                    break

        # Restore version tracking info
        self._meta_version = metadata.get("meta_version", 1)
        self._created_at = metadata.get("created_at", "")
        self._last_schema_hash = metadata.get("schema_hash", "")
