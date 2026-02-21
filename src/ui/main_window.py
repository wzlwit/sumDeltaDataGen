import time
from typing import Optional

from PyQt6.QtWidgets import (
    QMainWindow,
    QWidget,
    QVBoxLayout,
    QTabWidget,
    QStatusBar,
    QProgressBar,
    QLabel,
    QMessageBox,
    QDialog,
    QPushButton,
    QHBoxLayout,
    QTableWidgetItem,
    QHeaderView,
)
from PyQt6.QtCore import Qt, QTimer, QThread, pyqtSignal

from src.config.settings import SettingsManager


def format_elapsed(seconds: float) -> str:
    """Format elapsed time consistently as HH:MM:SS, MM:SS, or Xs."""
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


class CountWorker(QThread):
    """Worker thread for counting rows."""

    finished = pyqtSignal(int)  # Emits total row count
    error = pyqtSignal(str)  # Emits error message

    def __init__(self, storage, table_path: str, column_name: str):
        super().__init__()
        self.storage = storage
        self.table_path = table_path
        self.column_name = column_name

    def run(self):
        """Execute count query in background thread."""
        try:
            from src.storage.fabric_sql import FabricSQLStorage

            if isinstance(self.storage, FabricSQLStorage):
                total_rows = self.storage.get_row_count(self.table_path)
            else:
                df = self.storage.read_delta(self.table_path, columns=[self.column_name])
                total_rows = len(df) if df is not None else 0

            self.finished.emit(total_rows)
        except Exception as e:
            self.error.emit(str(e))


class DistinctWorker(QThread):
    """Worker thread for querying distinct values."""

    finished = pyqtSignal(object)  # Emits result DataFrame
    error = pyqtSignal(str)  # Emits error message
    status = pyqtSignal(str)  # Emits status updates

    def __init__(self, storage, table_path: str, column_name: str):
        super().__init__()
        self.storage = storage
        self.table_path = table_path
        self.column_name = column_name
        self._cancelled = False

    def run(self):
        """Execute distinct query in background thread."""
        try:
            self.status.emit("Querying distinct values...")
            from src.storage.fabric_sql import FabricSQLStorage

            if isinstance(self.storage, FabricSQLStorage):
                result = self.storage.read_distinct_values(self.table_path, self.column_name)
            else:
                df = self.storage.read_delta(self.table_path, columns=[self.column_name])
                if df is None or len(df) == 0:
                    raise ValueError("No data in table")
                result = df.unique().drop_nulls()

            if not self._cancelled:
                self.finished.emit(result)
        except Exception as e:
            if not self._cancelled:
                self.error.emit(str(e))

    def cancel(self):
        """Request cancellation."""
        self._cancelled = True


class SampleDataWorker(QThread):
    """Worker thread for loading sample data."""

    finished = pyqtSignal(object)  # Emits result DataFrame
    error = pyqtSignal(str)  # Emits error message

    def __init__(self, storage, table_path: str):
        super().__init__()
        self.storage = storage
        self.table_path = table_path
        self._cancelled = False

    def run(self):
        """Execute sample data query in background thread."""
        try:
            from src.storage.fabric_sql import FabricSQLStorage

            if isinstance(self.storage, FabricSQLStorage):
                sample_df = self.storage.read_delta(self.table_path, limit=5)
            else:
                try:
                    sample_df = self.storage.read_delta(self.table_path, limit=5)
                except TypeError:
                    df = self.storage.read_delta(self.table_path)
                    if df is None or len(df) == 0:
                        raise ValueError("Table is empty")
                    sample_df = df.head(5)

            if sample_df is None or len(sample_df) == 0:
                raise ValueError("Table is empty")

            if not self._cancelled:
                self.finished.emit(sample_df)
        except Exception as e:
            if not self._cancelled:
                self.error.emit(str(e))

    def cancel(self):
        self._cancelled = True


class MaxValuesWorker(QThread):
    """Worker thread for loading MAX values for measure columns."""

    progress = pyqtSignal(str, object)  # (column_name, max_value)
    finished = pyqtSignal()
    error = pyqtSignal(str, str)  # (column_name, error_message)

    def __init__(self, storage, table_path: str, measure_columns: list):
        super().__init__()
        self.storage = storage
        self.table_path = table_path
        self.measure_columns = measure_columns
        self._cancelled = False
        self._cursor = None

    def run(self):
        from src.storage.fabric_sql import FabricSQLStorage

        table_ref = None
        is_fabric = isinstance(self.storage, FabricSQLStorage)

        if is_fabric:
            try:
                table_ref = self.storage.get_table_ref(self.table_path)
            except ValueError as e:
                for col in self.measure_columns:
                    self.error.emit(col, str(e))
                self.finished.emit()
                return

        for col in self.measure_columns:
            if self._cancelled:
                break

            try:
                if is_fabric:
                    self.storage.acquire_lock()
                    try:
                        query = f"SELECT MAX([{col}]) FROM {table_ref}"
                        self._cursor = self.storage.get_cursor()
                        self._cursor.execute(query)
                        result = self._cursor.fetchone()
                        max_val = result[0] if result else None
                        self._cursor = None
                    finally:
                        self.storage.release_lock()
                else:
                    df = self.storage.read_delta(self.table_path, columns=[col])
                    max_val = df[col].max() if col in df.columns else None

                if not self._cancelled:
                    self.progress.emit(col, max_val)

            except Exception as e:
                if not self._cancelled:
                    self.error.emit(col, str(e))

        if not self._cancelled:
            self.finished.emit()

    def cancel(self):
        self._cancelled = True
        if self._cursor:
            try:
                self._cursor.cancel()
            except Exception:
                pass
            self._cursor = None


from src.ui.panels.source_panel import SourcePanel
from src.ui.panels.table_panel import TablePanel
from src.ui.panels.config_panel import ConfigPanel
from src.ui.panels.output_panel import OutputPanel


class MainWindow(QMainWindow):
    """Main application window for Sum Data Generator."""

    def __init__(self):
        super().__init__()
        self.settings_manager = SettingsManager()
        self._metadata_loaded = False
        self._metadata_dirty = False  # Track if metadata has changed since last save
        self._metadata_loader = None  # Store loader for reading dim values
        self._table_row_counts = {}  # Cache of table row counts
        self._table_stats = {}  # Cache of table column statistics (max values for measures)
        self._init_ui()
        self._connect_signals()
        self._setup_auto_save()

    def _init_ui(self):
        """Initialize the user interface."""
        self.setWindowTitle("Sum Data Generator")
        self.setMinimumSize(1200, 900)

        # Central widget with main layout
        central_widget = QWidget()
        self.setCentralWidget(central_widget)
        main_layout = QVBoxLayout(central_widget)

        # Tab widget for main panels
        self.tab_widget = QTabWidget()
        main_layout.addWidget(self.tab_widget)

        # Create panels with shared settings
        settings = self.settings_manager.settings

        self.source_panel = SourcePanel(settings)
        self.table_panel = TablePanel(settings)
        self.config_panel = ConfigPanel(settings)
        self.output_panel = OutputPanel(settings)

        # Add panels to tabs
        self.tab_widget.addTab(self.source_panel, "Source")
        self.tab_widget.addTab(self.table_panel, "Table Selection")
        self.tab_widget.addTab(self.config_panel, "Configuration")
        self.tab_widget.addTab(self.output_panel, "Output && Logs")

        # Disable tabs until metadata is loaded
        self._update_tab_states()

        # Status bar with progress
        self._create_status_bar()

    def _connect_signals(self):
        """Connect panel signals."""
        # Source panel signals
        self.source_panel.load_requested.connect(self._on_load_metadata)
        self.source_panel.load_from_file_requested.connect(self._on_load_meta_from_file)

        # Table panel signals
        self.table_panel.table_selected.connect(self._on_table_selected)
        self.table_panel.save_meta_requested.connect(self._on_save_meta)
        self.table_panel.generate_dim_requested.connect(self._on_generate_dim)
        self.table_panel.link_dim_requested.connect(self._on_link_dim)
        self.table_panel.metadata_changed.connect(self._mark_metadata_dirty)
        self.table_panel.load_sample_requested.connect(self._on_load_sample)
        self.table_panel.load_max_requested.connect(self._on_load_max)

        # Config panel signals
        self.config_panel.config_changed.connect(self._on_config_changed)

        # Output panel signals
        self.output_panel.generate_requested.connect(self._on_generate_requested)

    def _setup_auto_save(self):
        """Setup auto-save timer for metadata."""
        self._auto_save_timer = QTimer(self)
        self._auto_save_timer.timeout.connect(self._auto_save_metadata)
        self._auto_save_timer.start(60000)  # Auto-save every 60 seconds

    def _auto_save_metadata(self):
        """Auto-save metadata if path is available and there are changes."""
        if not self._metadata_loaded or not self._metadata_dirty:
            return

        folder_path = self.settings_manager.settings.meta_folder_path
        if not folder_path:
            return

        try:
            self._save_metadata_to_path(folder_path, show_status=True)
            self._metadata_dirty = False
        except Exception:
            pass  # Silent fail for auto-save

    def _mark_metadata_dirty(self):
        """Mark metadata as changed (needs save)."""
        self._metadata_dirty = True

    def _try_reconnect_source(self) -> bool:
        """Try to reconnect to data source using saved settings."""
        try:
            from src.services.metadata_loader import MetadataLoader
            from src.storage.base import AuthConfig, AuthMethod

            settings = self.settings_manager.settings

            # Check if we have Fabric SQL settings
            if settings.fabric_sql_server and settings.fabric_sql_database:
                # Check if we have a valid cached token
                if self.source_panel.is_token_valid():
                    fabric_credential = self.source_panel.get_fabric_credential()
                    fabric_token = self.source_panel.get_fabric_token()
                    source_path = f"fabric://{settings.fabric_sql_server}/{settings.fabric_sql_database}"
                    self._metadata_loader = MetadataLoader.from_path(
                        source_path, None,
                        fabric_credential=fabric_credential,
                        fabric_token=fabric_token,
                    )
                    self._metadata_loader.discover_tables()
                    self.output_panel.log("Reconnected to Fabric SQL", "info")
                    return True
                else:
                    # Need to re-authenticate - prompt user
                    from PyQt6.QtWidgets import QMessageBox, QApplication
                    reply = QMessageBox.question(
                        self,
                        "Authentication Required",
                        "Fabric SQL token expired or not available.\n\n"
                        "Would you like to login now?",
                        QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No
                    )
                    if reply == QMessageBox.StandardButton.Yes:
                        # Trigger browser login
                        from azure.identity import InteractiveBrowserCredential
                        self.status_label.setText("Opening browser for login...")
                        QApplication.processEvents()  # Update UI before blocking call
                        credential = InteractiveBrowserCredential()
                        try:
                            token = credential.get_token("https://database.windows.net/.default")
                        except Exception as auth_err:
                            self.status_label.setText("Login cancelled or failed")
                            self.output_panel.log(f"Login cancelled: {auth_err}", "warning")
                            return False

                        try:
                            self.source_panel._fabric_credential = credential
                            self.source_panel._fabric_token = token
                            # Now reconnect
                            source_path = f"fabric://{settings.fabric_sql_server}/{settings.fabric_sql_database}"
                            self._metadata_loader = MetadataLoader.from_path(
                                source_path, None,
                                fabric_credential=credential,
                                fabric_token=token,
                            )
                            self._metadata_loader.discover_tables()
                            self.output_panel.log("Authenticated and reconnected to Fabric SQL", "success")
                            self.status_label.setText("Connected to Fabric SQL")
                            return True
                        except Exception as conn_err:
                            self.output_panel.log(f"Connection failed: {conn_err}", "error")
                            return False
                    return False

            # Check if we have local/ADLS source path
            if settings.source_path:
                auth_config = None
                if settings.input_auth_method != "none":
                    auth_config = AuthConfig(
                        method=AuthMethod(settings.input_auth_method),
                        account_name=settings.input_account_name,
                        account_key=settings.input_account_key,
                        sas_token=settings.input_sas_token,
                    )
                self._metadata_loader = MetadataLoader.from_path(settings.source_path, auth_config)
                self._metadata_loader.discover_tables()
                self.output_panel.log("Reconnected to local/ADLS source", "info")
                return True

        except Exception as e:
            self.output_panel.log(f"Failed to reconnect to source: {e}", "warning")

        return False

    def _get_dataset_name(self) -> str:
        """Get dataset/database name with source type suffix for metadata filename."""
        settings = self.settings_manager.settings

        # For Fabric SQL, use database name + _fabric suffix
        if settings.fabric_sql_database:
            return f"{settings.fabric_sql_database}_fabric"

        # For ADLS, extract from source path + _adls suffix
        if settings.source_type == "adls" and settings.source_path:
            from pathlib import Path
            path = Path(settings.source_path)
            name = path.name or path.parent.name
            if name:
                return f"{name}_adls"

        # For local, extract from source path + _local suffix
        if settings.source_path:
            from pathlib import Path
            path = Path(settings.source_path)
            name = path.name or path.parent.name
            if name:
                return f"{name}_local"

        return "unknown"

    def _save_metadata_to_path(self, folder_path: str, show_status: bool = True, skip_dim_values: bool = False):
        """Save metadata to the specified folder."""
        import json
        from pathlib import Path

        metadata = self.table_panel.get_metadata_for_save()

        # Add source connection info
        settings = self.settings_manager.settings
        metadata["source_info"] = {
            "source_type": settings.source_type,
            "source_path": settings.source_path,
            "fabric_sql_server": settings.fabric_sql_server,
            "fabric_sql_database": settings.fabric_sql_database,
            "input_auth_method": settings.input_auth_method,
            "input_account_name": settings.input_account_name,
        }

        # Load distinct values for dim tables if loader is available (skip during progress saves)
        if self._metadata_loader and not skip_dim_values:
            dim_values = self._load_dim_distinct_values()
            if dim_values:
                metadata["dim_values"] = dim_values

        # Add cached row counts
        if self._table_row_counts:
            metadata["table_row_counts"] = self._table_row_counts

        # Add cached column statistics
        if self._table_stats:
            metadata["table_stats"] = self._table_stats

        # Generate filename: meta_[db/dataset name].json
        dataset_name = self._get_dataset_name()
        filename = f"meta_{dataset_name}.json"
        file_path = Path(folder_path) / filename
        with open(file_path, "w", encoding="utf-8") as f:
            json.dump(metadata, f, indent=2)

        if show_status:
            from datetime import datetime
            timestamp = datetime.now().strftime("%H:%M:%S")
            self.output_panel.log(f"Auto-saved metadata to {file_path}", "info")
            # Update path display and filename with timestamp
            self.table_panel.update_meta_path_display(folder_path)
            self.table_panel.update_filename_preview(filename, f"Auto-saved: {timestamp}")

    def _load_dim_distinct_values(self) -> dict:
        """Load distinct values for dim table key columns."""
        dim_values = {}
        if not self._metadata_loader:
            return dim_values

        try:
            for dim_table in self._metadata_loader.get_dim_tables():
                try:
                    # Read dim table data using read_delta
                    df = self._metadata_loader.storage.read_delta(dim_table.path)
                    if df is not None and len(df) > 0:
                        # Get first column (usually the key) distinct values
                        key_col = df.columns[0]
                        distinct_vals = df[key_col].drop_nulls().unique().to_list()
                        # Convert to JSON-serializable types
                        serializable_vals = [
                            str(v) if not isinstance(v, (str, int, float, bool)) else v
                            for v in distinct_vals[:1000]
                        ]
                        dim_values[dim_table.name] = {
                            "key_column": key_col,
                            "values": serializable_vals,
                            "total_count": len(distinct_vals),
                        }
                except Exception:
                    pass  # Skip tables that can't be read
        except Exception:
            pass

        return dim_values

    def _create_status_bar(self):
        """Create status bar with progress indicator."""
        self.status_bar = QStatusBar()
        self.setStatusBar(self.status_bar)

        # Status label (left side - core info)
        self.status_label = QLabel("Ready - Load metadata to begin")
        self.status_bar.addWidget(self.status_label, stretch=1)

        # Auto-save label (right side - timestamp)
        self.auto_save_label = QLabel("")
        self.auto_save_label.setStyleSheet("color: gray;")
        self.status_bar.addPermanentWidget(self.auto_save_label)

        # Progress bar (hidden by default)
        self.progress_bar = QProgressBar()
        self.progress_bar.setMaximumWidth(200)
        self.progress_bar.setVisible(False)
        self.status_bar.addPermanentWidget(self.progress_bar)

    def _update_tab_states(self):
        """Enable/disable tabs based on metadata state."""
        # Table Selection, Configuration, and Output tabs require metadata
        self.tab_widget.setTabEnabled(1, self._metadata_loaded)
        self.tab_widget.setTabEnabled(2, self._metadata_loaded)
        self.tab_widget.setTabEnabled(3, self._metadata_loaded)

    def _on_load_metadata(self):
        """Handle Gen Meta button click."""
        source_path = self.source_panel.get_source_path()
        if not source_path:
            self.show_error("Error", "Please enter a source path")
            return

        self._load_metadata(source_path)

    def _on_save_meta(self, folder_path: str):
        """Handle Save Meta button click."""
        from pathlib import Path

        if not self._metadata_loaded:
            self.show_error("Error", "No metadata to save")
            return

        try:
            self._save_metadata_to_path(folder_path, show_status=False)

            # Save the folder path for future use
            self.settings_manager.settings.meta_folder_path = folder_path
            self.settings_manager.save()

            self._metadata_dirty = False
            dataset_name = self._get_dataset_name()
            filename = f"meta_{dataset_name}.json"
            file_path = Path(folder_path) / filename
            self.source_panel.set_status(f"Metadata saved to {file_path}")
            self.output_panel.log(f"Metadata saved to {file_path}", "success")
            # Update path display
            self.table_panel.update_meta_path_display(folder_path)
            # Update filename with saved timestamp
            from datetime import datetime
            timestamp = datetime.now().strftime("%H:%M:%S")
            self.table_panel.update_filename_preview(filename, f"Saved: {timestamp}")

        except Exception as e:
            self.show_error("Error", f"Failed to save metadata: {e}")

    def _on_generate_dim(self, column_name: str):
        """Handle generate dim table request - creates a new dim table from distinct values."""
        # Check prerequisites
        meta_folder = self.settings_manager.settings.meta_folder_path
        if not meta_folder:
            self.show_error("Error", "Please set a metadata folder path first (Save Meta)")
            return

        selected_table = self.table_panel.get_selected_table()
        if not selected_table:
            self.show_error("Error", "No sum table selected")
            return

        # Ask user to choose method
        msg_box = QMessageBox(self)
        msg_box.setWindowTitle("Generate Dim Table")
        msg_box.setText(f"Generate dimension table for column '{column_name}':\n\nChoose source:")
        from_source_btn = msg_box.addButton("From Source (Query DB)", QMessageBox.ButtonRole.AcceptRole)
        from_list_btn = msg_box.addButton("From List (Manual Entry)", QMessageBox.ButtonRole.AcceptRole)
        cancel_btn = msg_box.addButton("Cancel", QMessageBox.ButtonRole.RejectRole)
        msg_box.setDefaultButton(from_source_btn)
        msg_box.exec()

        if msg_box.clickedButton() == cancel_btn:
            return
        elif msg_box.clickedButton() == from_list_btn:
            self._generate_dim_from_list(column_name, meta_folder, selected_table)
        else:
            self._generate_dim_from_source(column_name, meta_folder, selected_table)

    def _generate_dim_from_source(self, column_name: str, meta_folder: str, selected_table: str):
        """Generate dim table by querying the source database."""
        if not self._metadata_loader:
            # Try to reconnect to source based on saved settings
            if not self._try_reconnect_source():
                self.show_error(
                    "Error",
                    "No data source available.\n\n"
                    "To generate dim tables, please:\n"
                    "1. Go to Source tab\n"
                    "2. Click 'Gen Meta' to connect to data source"
                )
                return

        # Get sum table info from table_panel (loaded from metadata)
        sum_table_path = self.table_panel.get_table_path(selected_table)
        if not sum_table_path:
            self.show_error("Error", f"Sum table '{selected_table}' path not found in metadata")
            return

        self.output_panel.start_operation(f"Generate dim table for {column_name}")
        self.output_panel.log(f"Table path: {sum_table_path}", "info")

        # Store context for completion handler
        self._gen_dim_context = {
            "column_name": column_name,
            "meta_folder": meta_folder,
            "selected_table": selected_table,
            "table_path": sum_table_path,
        }

        # Check if we have a cached row count
        cached_count = self._table_row_counts.get(selected_table)
        if cached_count:
            msg_box = QMessageBox(self)
            msg_box.setWindowTitle("Use Cached Row Count?")
            msg_box.setText(
                f"Cached row count: {cached_count:,} rows\n\n"
                f"Use cached count or count again?\n\n"
                f"(Counting large tables can take time)"
            )
            use_cached_btn = msg_box.addButton("Use Cached", QMessageBox.ButtonRole.YesRole)
            count_again_btn = msg_box.addButton("Count Again", QMessageBox.ButtonRole.NoRole)
            msg_box.setDefaultButton(use_cached_btn)
            msg_box.exec()

            if msg_box.clickedButton() == use_cached_btn:
                # Use cached count, skip to distinct query
                self._gen_dim_context["total_rows"] = cached_count
                self.output_panel.log(f"Using cached row count: {cached_count:,} rows", "info")

                # Ask if they want to proceed with distinct query
                reply2 = QMessageBox.question(
                    self,
                    "Continue with Distinct Query?",
                    f"Table has {cached_count:,} total rows (cached).\n\n"
                    f"Query distinct values for '{column_name}'?",
                    QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No
                )
                if reply2 == QMessageBox.StandardButton.Yes:
                    self._start_distinct_query()
                else:
                    self.output_panel.log("Generate dim cancelled by user", "info")
                return

        # Phase 1: Count total rows first
        self._query_dialog = QDialog(self)
        self._query_dialog.setWindowTitle("Counting Rows")
        self._query_dialog.setModal(True)
        self._query_dialog.setMinimumWidth(400)

        layout = QVBoxLayout(self._query_dialog)
        self._query_status_label = QLabel(f"Counting rows in table...")
        layout.addWidget(self._query_status_label)

        progress = QProgressBar()
        progress.setRange(0, 0)  # Indeterminate
        layout.addWidget(progress)

        cancel_btn = QPushButton("Cancel")
        cancel_btn.clicked.connect(self._cancel_generate_dim)
        layout.addWidget(cancel_btn)

        # Track start time and setup timer
        self._query_start_time = time.time()
        self._elapsed_timer = QTimer(self._query_dialog)
        self._elapsed_timer.timeout.connect(self._update_elapsed_time)
        self._elapsed_timer.start(100)  # Update every 100ms

        # Start count worker
        self._count_worker = CountWorker(
            self._metadata_loader.storage,
            sum_table_path,
            column_name
        )
        self._count_worker.finished.connect(self._on_count_finished)
        self._count_worker.error.connect(self._on_query_error)
        self._count_worker.start()

        self._query_dialog.exec()

    def _on_count_finished(self, total_rows: int):
        """Handle count completion - show count and ask user to continue."""
        if hasattr(self, '_elapsed_timer'):
            self._elapsed_timer.stop()

        # Calculate elapsed time
        elapsed = time.time() - self._query_start_time
        time_str = format_elapsed(elapsed)

        ctx = self._gen_dim_context
        column_name = ctx["column_name"]
        ctx["total_rows"] = total_rows

        # Cache the row count
        selected_table = ctx["selected_table"]
        self._table_row_counts[selected_table] = total_rows
        self._mark_metadata_dirty()

        # Update dialog to show count result
        self._query_status_label.setText(
            f"Count completed: {total_rows:,} rows (took {time_str})\n\n"
            f"Continue to query distinct values for '{column_name}'?"
        )
        self.output_panel.log(f"Table has {total_rows:,} rows (counted in {time_str})", "info")

        # Change cancel button to Yes/No buttons
        layout = self._query_dialog.layout()

        # Remove old cancel button
        if layout.count() > 2:
            item = layout.takeAt(layout.count() - 1)
            if item.widget():
                item.widget().deleteLater()

        # Add Yes/No buttons
        button_layout = QHBoxLayout()
        yes_btn = QPushButton("Yes, Continue")
        no_btn = QPushButton("No, Cancel")
        button_layout.addWidget(yes_btn)
        button_layout.addWidget(no_btn)
        layout.addLayout(button_layout)

        yes_btn.clicked.connect(lambda: self._on_count_continue(True))
        no_btn.clicked.connect(lambda: self._on_count_continue(False))

    def _on_count_continue(self, should_continue: bool):
        """Handle user decision after count."""
        self._query_dialog.accept()

        if not should_continue:
            self.output_panel.log("Generate dim cancelled by user", "info")
            return

        # Phase 2: Query distinct values
        self._start_distinct_query()

    def _start_distinct_query(self):
        """Start the distinct values query (phase 2)."""
        ctx = self._gen_dim_context

        # Create progress dialog for distinct query
        self._query_dialog = QDialog(self)
        self._query_dialog.setWindowTitle("Querying Distinct Values")
        self._query_dialog.setModal(True)
        self._query_dialog.setMinimumWidth(400)

        layout = QVBoxLayout(self._query_dialog)
        self._query_base_message = f"Querying distinct values for '{ctx['column_name']}'...\n({ctx['total_rows']:,} total rows)"
        self._query_status_label = QLabel(self._query_base_message)
        layout.addWidget(self._query_status_label)

        progress = QProgressBar()
        progress.setRange(0, 0)  # Indeterminate
        layout.addWidget(progress)

        cancel_btn = QPushButton("Cancel")
        cancel_btn.clicked.connect(self._cancel_generate_dim)
        layout.addWidget(cancel_btn)

        # Track start time and setup timer
        self._query_start_time = time.time()
        self._elapsed_timer = QTimer(self._query_dialog)
        self._elapsed_timer.timeout.connect(self._update_elapsed_time)
        self._elapsed_timer.start(100)  # Update every 100ms

        # Start distinct worker
        self._distinct_worker = DistinctWorker(
            self._metadata_loader.storage,
            ctx["table_path"],
            ctx["column_name"]
        )
        self._distinct_worker.status.connect(self._on_query_status)
        self._distinct_worker.finished.connect(self._on_distinct_finished)
        self._distinct_worker.error.connect(self._on_query_error)
        self._distinct_worker.start()

        self._query_dialog.exec()

    def _update_elapsed_time(self):
        """Update the elapsed time display in query dialog."""
        if not hasattr(self, '_query_start_time'):
            return

        elapsed = time.time() - self._query_start_time
        time_str = format_elapsed(elapsed)

        if hasattr(self, '_query_base_message'):
            # For distinct query with base message
            self._query_status_label.setText(f"{self._query_base_message}\n\nElapsed: {time_str}")
        else:
            # For count query
            self._query_status_label.setText(f"Counting rows in table...\n\nElapsed: {time_str}")

    def _on_query_status(self, message: str):
        """Handle status update from query worker."""
        self._query_status_label.setText(message)
        self.output_panel.log(message, "info")

    def _on_distinct_finished(self, distinct_values):
        """Handle successful distinct query completion."""
        import polars as pl
        from pathlib import Path
        from src.services.metadata_loader import TableInfo

        if hasattr(self, '_elapsed_timer'):
            self._elapsed_timer.stop()

        # Calculate elapsed time
        elapsed = time.time() - self._query_start_time
        time_str = format_elapsed(elapsed)

        self._query_dialog.accept()

        ctx = self._gen_dim_context
        column_name = ctx["column_name"]
        meta_folder = ctx["meta_folder"]
        total_rows = ctx.get("total_rows", 0)

        try:
            count = len(distinct_values)
            self.output_panel.log(
                f"Found {count:,} distinct values from {total_rows:,} total rows (took {time_str})",
                "success"
            )

            # Create dim table with key and name columns
            dim_name = f"dim_{column_name.lower().replace('_id', '').replace('_key', '')}"
            key_col = f"{column_name}"
            name_col = f"{column_name.replace('_id', '').replace('_key', '')}_name"

            # Build dim dataframe
            dim_df = distinct_values.rename({column_name: key_col})
            dim_df = dim_df.with_columns(
                pl.col(key_col).cast(pl.Utf8).alias(name_col)
            )

            # Save as Delta table in meta folder
            dim_path = Path(meta_folder) / dim_name
            dim_path.mkdir(parents=True, exist_ok=True)
            self.output_panel.log(f"Saving dim table to {dim_path}...", "info")
            dim_df.write_delta(str(dim_path), mode="overwrite")

            # Add to dim tables list in UI
            new_dim_table = TableInfo(
                name=dim_name,
                path=str(dim_path),
                table_type="dim"
            )
            self.table_panel.add_dim_table(new_dim_table, dim_df.schema)

            # Link the column to the new dim table
            self.table_panel.link_column_to_dim(column_name, dim_name)

            self._mark_metadata_dirty()
            self.output_panel.log(f"Created '{dim_name}' with {count:,} rows (from {total_rows:,} source rows)", "success")
            self.output_panel.end_operation(success=True)
            self.status_label.setText(f"Generated {dim_name} ({count:,} distinct from {total_rows:,} rows)")

        except Exception as e:
            self.show_error("Error", f"Failed to create dim table: {e}")
            self.output_panel.log(f"Error: {e}", "error")
            self.output_panel.end_operation(success=False)

    def _generate_dim_from_list(self, column_name: str, meta_folder: str, selected_table: str):
        """Generate dim table from manually entered list of values."""
        from PyQt6.QtWidgets import QDialog, QVBoxLayout, QTextEdit, QDialogButtonBox, QLabel
        import polars as pl
        from pathlib import Path
        from src.services.metadata_loader import TableInfo

        # Create input dialog
        dialog = QDialog(self)
        dialog.setWindowTitle(f"Enter Values for {column_name}")
        dialog.setMinimumSize(500, 400)

        layout = QVBoxLayout(dialog)

        # Instructions
        instructions = QLabel(
            f"Enter distinct values for '{column_name}':\n\n"
            "• One value per line, OR\n"
            "• Comma-separated values\n"
            "• Duplicates will be removed automatically"
        )
        layout.addWidget(instructions)

        # Text input
        text_edit = QTextEdit()
        text_edit.setPlaceholderText("Example:\nvalue1\nvalue2\nvalue3\n\nOr: value1, value2, value3")
        layout.addWidget(text_edit)

        # Buttons
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        layout.addWidget(buttons)

        if dialog.exec() != QDialog.DialogCode.Accepted:
            self.output_panel.log("Generate dim from list cancelled", "info")
            return

        # Parse input
        input_text = text_edit.toPlainText().strip()
        if not input_text:
            self.show_error("Error", "No values entered")
            return

        # Split by newline or comma
        if '\n' in input_text:
            values = [v.strip() for v in input_text.split('\n') if v.strip()]
        else:
            values = [v.strip() for v in input_text.split(',') if v.strip()]

        if not values:
            self.show_error("Error", "No valid values found")
            return

        # Remove duplicates while preserving order
        seen = set()
        unique_values = []
        for v in values:
            if v not in seen:
                seen.add(v)
                unique_values.append(v)

        self.output_panel.log(f"Parsed {len(unique_values)} unique values from input", "info")

        try:
            # Create dim table with key and name columns
            dim_name = f"dim_{column_name.lower().replace('_id', '').replace('_key', '')}"
            key_col = column_name
            name_col = f"{column_name.replace('_id', '').replace('_key', '')}_name"

            # Build dim dataframe
            dim_df = pl.DataFrame({key_col: unique_values})
            dim_df = dim_df.with_columns(
                pl.col(key_col).cast(pl.Utf8).alias(name_col)
            )

            # Save as Delta table in meta folder
            dim_path = Path(meta_folder) / dim_name
            dim_path.mkdir(parents=True, exist_ok=True)
            self.output_panel.log(f"Saving dim table to {dim_path}...", "info")
            dim_df.write_delta(str(dim_path), mode="overwrite")

            # Add to dim tables list in UI
            new_dim_table = TableInfo(
                name=dim_name,
                path=str(dim_path),
                table_type="dim"
            )
            self.table_panel.add_dim_table(new_dim_table, dim_df.schema)

            # Link the column to the new dim table
            self.table_panel.link_column_to_dim(column_name, dim_name)

            self._mark_metadata_dirty()
            self.output_panel.log(
                f"Created dim table '{dim_name}' with {len(unique_values)} rows from manual entry",
                "success"
            )
            self.status_label.setText(f"Generated {dim_name} ({len(unique_values)} values from list)")

        except Exception as e:
            self.show_error("Error", f"Failed to create dim table: {e}")
            self.output_panel.log(f"Error: {e}", "error")

    def _on_query_error(self, error_message: str):
        """Handle query error."""
        if hasattr(self, '_elapsed_timer'):
            self._elapsed_timer.stop()
        self._query_dialog.reject()
        self.output_panel.log(f"Query error: {error_message}", "error")

        reply = QMessageBox.question(
            self,
            "Generate Dim Failed",
            f"Query failed:\n{error_message}\n\n"
            "Would you like to go to Source tab to reconnect?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No
        )
        if reply == QMessageBox.StandardButton.Yes:
            self.tab_widget.setCurrentIndex(0)
            self._metadata_loader = None

    def _cancel_generate_dim(self):
        """Cancel the generate dim operation."""
        if hasattr(self, '_elapsed_timer'):
            self._elapsed_timer.stop()
        # Cancel count worker if running
        if hasattr(self, '_count_worker') and self._count_worker.isRunning():
            self._count_worker.terminate()
            self._count_worker.wait(1000)
        # Cancel distinct worker if running
        if hasattr(self, '_distinct_worker') and self._distinct_worker.isRunning():
            self._distinct_worker.cancel()
            self._distinct_worker.terminate()
            self._distinct_worker.wait(1000)
        self._query_dialog.reject()
        self.output_panel.log("Generate dim cancelled by user", "warning")

    def _on_link_dim(self, column_name: str, dim_table: str):
        """Handle linking column to existing dim table."""
        self._mark_metadata_dirty()
        self.output_panel.log(f"Linked '{column_name}' to '{dim_table}'", "success")
        self.status_label.setText(f"Linked {column_name} → {dim_table}")

    def _on_load_sample(self, table_name: str):
        """Handle Load Sample Data request from table panel."""
        if hasattr(self, '_sample_worker') and self._sample_worker.isRunning():
            self.output_panel.log("Sample data load already in progress", "warning")
            return

        if not self._metadata_loader:
            if not self._try_reconnect_source():
                self.show_error("Error", "No data source available. Please reconnect in Source tab.")
                return

        table_path = self.table_panel.get_table_path(table_name)
        if not table_path:
            self.show_error("Error", f"Table path not found for '{table_name}'")
            return

        self.output_panel.start_operation(f"Load sample data from {table_name}")
        self.table_panel.load_sample_btn.setEnabled(False)

        self._sample_worker = SampleDataWorker(self._metadata_loader.storage, table_path)
        self._sample_worker.finished.connect(lambda df: self._on_sample_loaded(df, table_name))
        self._sample_worker.error.connect(self._on_sample_error)
        self._sample_worker.start()

    def _on_sample_loaded(self, sample_df, table_name: str):
        """Handle sample data loaded successfully."""
        self.table_panel.update_sample_data(sample_df)
        self.table_panel.load_sample_btn.setEnabled(True)
        self.output_panel.end_operation(success=True)

    def _on_sample_error(self, error_msg: str):
        """Handle sample data loading error."""
        self.table_panel.load_sample_btn.setEnabled(True)
        self.output_panel.log(f"Error: {error_msg}", "error")
        self.output_panel.end_operation(success=False)

    def _on_load_max(self, table_name: str):
        """Handle Load Max Values request from table panel."""
        if hasattr(self, '_max_worker') and self._max_worker.isRunning():
            self.output_panel.log("MAX values load already in progress", "warning")
            return

        if not self._metadata_loader:
            if not self._try_reconnect_source():
                self.show_error("Error", "No data source available. Please reconnect in Source tab.")
                return

        table_path = self.table_panel.get_table_path(table_name)
        if not table_path:
            self.show_error("Error", f"Table path not found for '{table_name}'")
            return

        schema = self.table_panel._schemas.get(table_name)
        if not schema:
            self.output_panel.log(f"No schema found for table: {table_name}", "error")
            return

        # Get measure columns using display roles (respects FK override)
        display_roles = self.table_panel.get_display_roles(table_name)
        measure_columns = [col.name for col in schema.columns if display_roles.get(col.name) == "measure"]

        if not measure_columns:
            self.show_info("No Measures", "This table has no measure columns to query.")
            return

        self.output_panel.start_operation(f"Load MAX values for {len(measure_columns)} columns")
        self.status_label.setText(f"Loading MAX values (0/{len(measure_columns)})...")
        self.table_panel.load_max_btn.setEnabled(False)

        # Store count for progress tracking
        self._max_total_columns = len(measure_columns)
        self._max_loaded_count = 0

        self._max_worker = MaxValuesWorker(self._metadata_loader.storage, table_path, measure_columns)
        self._max_worker.progress.connect(lambda col, val: self._on_max_progress(table_name, col, val))
        self._max_worker.finished.connect(self._on_max_finished)
        self._max_worker.error.connect(self._on_max_error)
        self._max_worker.start()

    def _on_max_progress(self, table_name: str, col_name: str, max_val):
        """Handle a single MAX value loaded."""
        # Convert max_val to JSON-serializable type
        if max_val is not None:
            try:
                # Handle Decimal, numpy types, etc.
                max_val = float(max_val)
            except (TypeError, ValueError):
                max_val = str(max_val)

        # Update cache
        if table_name not in self._table_stats:
            self._table_stats[table_name] = {}
        self._table_stats[table_name][col_name] = {"max": max_val}

        # Update progress count and status bar
        self._max_loaded_count = getattr(self, '_max_loaded_count', 0) + 1
        total = getattr(self, '_max_total_columns', 0)
        self.status_label.setText(f"Loading MAX values ({self._max_loaded_count}/{total})...")

        # Update UI
        self.table_panel.update_max_value(col_name, max_val)
        self.output_panel.log(f"Loaded MAX for {col_name}: {max_val}", "info", show_elapsed=True)

        # Save metadata after each column completes (quick save without dim values)
        folder_path = self.settings_manager.settings.meta_folder_path
        if folder_path:
            try:
                self._save_metadata_to_path(folder_path, show_status=False, skip_dim_values=True)
            except Exception as e:
                self.output_panel.log(f"Failed to save after {col_name}: {e}", "warning")

    def _on_max_finished(self):
        """Handle all MAX values loaded."""
        self.table_panel.load_max_btn.setEnabled(True)
        total = getattr(self, '_max_total_columns', 0)
        self.status_label.setText(f"Loaded MAX values for {total} columns")

        # Final save to ensure everything is persisted
        folder_path = self.settings_manager.settings.meta_folder_path
        if folder_path:
            try:
                self._save_metadata_to_path(folder_path, show_status=True)
                self.output_panel.end_operation(success=True)
            except Exception as e:
                self.output_panel.log(f"Failed to save metadata: {e}", "warning")
                self.output_panel.end_operation(success=False)
        else:
            self.output_panel.log("No save path set", "warning")
            self.output_panel.end_operation(success=True)

    def _on_max_error(self, col_name: str, error_msg: str):
        """Handle error loading a MAX value."""
        self.table_panel.update_max_value(col_name, "ERROR")
        self.output_panel.log(f"Error loading MAX for {col_name}: {error_msg}", "warning")

    def _load_dim_tables_from_folder(self, folder_path: str):
        """Discover and load dim tables from the meta folder."""
        from pathlib import Path
        from src.services.metadata_loader import TableInfo
        from src.storage.local import LocalStorage

        try:
            meta_path = Path(folder_path)
            if not meta_path.exists():
                self.output_panel.log(f"Meta folder does not exist: {folder_path}", "warning")
                return

            self.output_panel.log(f"Scanning meta folder for dim tables: {folder_path}", "info")

            # Scan for delta tables in the folder
            dim_tables = []
            for item in meta_path.iterdir():
                if not item.is_dir():
                    continue

                # Check if it's a delta table (has _delta_log)
                delta_log = item / "_delta_log"
                if not delta_log.exists():
                    continue

                # Check if it's a dim table
                table_name = item.name
                if not table_name.startswith("dim_"):
                    self.output_panel.log(f"Skipping non-dim table: {table_name}", "info")
                    continue

                # Skip if already in metadata
                if any(t.name == table_name for t in self.table_panel._dim_tables):
                    self.output_panel.log(f"Dim table already loaded: {table_name}", "info")
                    continue

                self.output_panel.log(f"Found new dim table: {table_name}", "info")
                # Add to dim tables list
                dim_tables.append(TableInfo(
                    name=table_name,
                    path=str(item),
                    table_type="dim",
                ))

            self.output_panel.log(f"Found {len(dim_tables)} new dim tables to load", "info")

            if dim_tables:
                # Load schemas for discovered dim tables
                storage = LocalStorage(folder_path)
                for dim_table in dim_tables:
                    try:
                        # Get raw schema (polars schema dict)
                        raw_schema = storage.get_schema(dim_table.path)
                        self.table_panel.add_dim_table(dim_table, raw_schema)
                        self.output_panel.log(f"Loaded dim table: {dim_table.name}", "success")
                    except Exception as e:
                        self.output_panel.log(f"Failed to load dim table {dim_table.name}: {e}", "error")
                        import traceback
                        traceback.print_exc()

        except Exception as e:
            self.output_panel.log(f"Error discovering dim tables: {e}", "error")
            import traceback
            traceback.print_exc()

    def _on_load_meta_from_file(self, file_path: str):
        """Handle Meta From File button click."""
        import json
        from pathlib import Path

        try:
            with open(file_path, "r", encoding="utf-8") as f:
                metadata = json.load(f)

            # Restore source configuration from metadata
            source_info = metadata.get("source_info", {})
            if source_info:
                settings = self.settings_manager.settings
                settings.source_type = source_info.get("source_type", "local")
                settings.source_path = source_info.get("source_path", "")
                settings.fabric_sql_server = source_info.get("fabric_sql_server", "")
                settings.fabric_sql_database = source_info.get("fabric_sql_database", "")
                settings.input_auth_method = source_info.get("input_auth_method", "none")
                settings.input_account_name = source_info.get("input_account_name", "")
                self.settings_manager.save()

                # Update source panel UI to reflect loaded source type
                self.source_panel._load_from_settings()

                source_type = source_info.get("source_type", "local")
                self.output_panel.log(f"Source type from metadata: {source_type}", "info")

            # Load metadata into table panel
            self.table_panel.load_metadata_from_dict(metadata)

            # Load cached row counts
            self._table_row_counts = metadata.get("table_row_counts", {})

            # Load cached column statistics
            self._table_stats = metadata.get("table_stats", {})
            self.table_panel.set_table_stats(self._table_stats)

            # Discover and load dim tables from the meta folder
            folder_path = str(Path(file_path).parent)
            self._load_dim_tables_from_folder(folder_path)

            # Refresh schema display to update "Link to Existing" menu
            selected_table = self.table_panel.get_selected_table()
            if selected_table:
                self.table_panel._update_schema_display(selected_table)

            # Enable other tabs
            self._metadata_loaded = True
            self.source_panel.set_metadata_loaded(True)
            self._update_tab_states()

            # Auto-switch to Table Selection tab
            self.tab_widget.setCurrentIndex(1)

            # Trigger initial table selection if available
            if self.table_panel.get_selected_table():
                self._on_table_selected(self.table_panel.get_selected_table())

            # Save the folder path for future use
            folder_path = str(Path(file_path).parent)
            self.settings_manager.settings.meta_folder_path = folder_path
            self.settings_manager.save()

            # Update filename preview (use loaded filename)
            loaded_filename = Path(file_path).name
            self.table_panel.update_filename_preview(loaded_filename)

            # Show loaded from file status
            self.auto_save_label.setText("Loaded from file")

            msg = f"Metadata loaded from {file_path}"
            self.source_panel.set_status(msg)
            self.output_panel.log(msg, "success")

            # Try to auto-reconnect to source if Fabric SQL with cached token
            if source_info.get("source_type") == "fabric_sql":
                if self.source_panel.is_token_valid():
                    self.output_panel.log("Attempting auto-reconnect to Fabric SQL...", "info")
                    if self._try_reconnect_source():
                        self.output_panel.log("Auto-reconnected to Fabric SQL", "success")
                    else:
                        self.output_panel.log("Auto-reconnect failed. Use Source tab to connect.", "warning")
                else:
                    self.output_panel.log("Fabric SQL token expired. Use Source tab to reconnect.", "warning")

        except Exception as e:
            self.show_error("Error", f"Failed to load metadata: {e}")

    def _load_metadata(self, source_path: str, rescan: bool = False):
        """Load metadata from the source path.

        This is a placeholder - actual loading will be done via worker thread in Phase 6.
        """
        self.source_panel.set_loading(True)
        self.show_progress("Loading metadata...")

        try:
            from src.services.metadata_loader import MetadataLoader
            from src.services.schema_analyzer import SchemaAnalyzer
            from src.storage.base import AuthConfig, AuthMethod

            # Build auth config if ADLS
            auth_config = None
            fabric_credential = None
            fabric_token = None

            if self.source_panel.is_adls():
                self.source_panel.save_to_settings()
                settings = self.settings_manager.settings
                auth_config = AuthConfig(
                    method=AuthMethod(settings.input_auth_method),
                    account_name=settings.input_account_name,
                    account_key=settings.input_account_key,
                    sas_token=settings.input_sas_token,
                )
            elif self.source_panel.is_fabric_sql():
                # Reuse credential/token from connection
                fabric_credential = self.source_panel.get_fabric_credential()
                fabric_token = self.source_panel.get_fabric_token()

            # Load metadata
            loader = MetadataLoader.from_path(
                source_path, auth_config,
                fabric_credential=fabric_credential,
                fabric_token=fabric_token,
            )
            dim_tables, sum_tables = loader.discover_tables()

            if not sum_tables:
                self.source_panel.set_status("No sum tables found", is_error=True)
                self.hide_progress()
                self.source_panel.set_loading(False)
                return

            # Analyze schemas
            analyzer = SchemaAnalyzer(loader.storage)
            schemas = analyzer.analyze_multiple(dim_tables + sum_tables)

            # Update table panel (preserve existing _table_stats - MAX values are not overwritten)
            self.table_panel.set_tables(dim_tables, sum_tables, schemas)
            self.table_panel.set_table_stats(self._table_stats)  # Pass existing stats, don't reset

            # Store loader for later use (reading dim values)
            self._metadata_loader = loader

            # Enable other tabs
            self._metadata_loaded = True
            self._metadata_dirty = True  # Mark as dirty after loading
            self.source_panel.set_metadata_loaded(True)
            self._update_tab_states()

            # Auto-switch to Table Selection tab
            self.tab_widget.setCurrentIndex(1)

            # Trigger initial table selection if available
            if self.table_panel.get_selected_table():
                self._on_table_selected(self.table_panel.get_selected_table())

            # Update status
            msg = f"Loaded {len(dim_tables)} dim tables, {len(sum_tables)} sum tables"
            self.source_panel.set_status(msg)
            self.status_label.setText(msg)
            self.output_panel.log(msg, "success")

            # Discover and load dim tables from the meta folder (if set)
            meta_folder = self.settings_manager.settings.meta_folder_path
            if meta_folder:
                self._load_dim_tables_from_folder(meta_folder)
                # Refresh schema display to update "Link to Existing" menu
                selected_table = self.table_panel.get_selected_table()
                if selected_table:
                    self.table_panel._update_schema_display(selected_table)

            # Update filename preview with "Not saved" status
            dataset_name = self._get_dataset_name()
            filename = f"meta_{dataset_name}.json"
            self.table_panel.update_filename_preview(filename, "Not saved")

            # Save settings
            self.source_panel.save_to_settings()
            self.settings_manager.save()

        except Exception as e:
            self.source_panel.set_status(f"Error: {e}", is_error=True)
            self.output_panel.log(f"Error loading metadata: {e}", "error")

        finally:
            self.hide_progress()
            self.source_panel.set_loading(False)

    def _on_table_selected(self, table_name: str):
        """Handle sum table selection change."""
        # Update partition candidates in config panel
        candidates = self.table_panel.get_partition_candidates()
        self.config_panel.set_partition_candidates(candidates)

        # Update output table name preview
        rows = self.config_panel.get_rows_per_interval()
        self.output_panel.update_table_name_preview(table_name, rows)

        self.status_label.setText(f"Selected: {table_name}")

    def _on_config_changed(self):
        """Handle configuration changes."""
        # Update output table name with new rows per interval
        table_name = self.table_panel.get_selected_table()
        if table_name:
            rows = self.config_panel.get_rows_per_interval()
            self.output_panel.update_table_name_preview(table_name, rows)

    def _on_generate_requested(self):
        """Handle Generate Data button click."""
        # Validate
        is_valid, error = self.output_panel.is_valid()
        if not is_valid:
            self.show_error("Validation Error", error)
            return

        table_name = self.table_panel.get_selected_table()
        if not table_name:
            self.show_error("Validation Error", "Please select a sum table")
            return

        days = self.config_panel.get_days_to_refresh()
        if days <= 0:
            self.show_error("Validation Error", "Days to refresh must be greater than 0")
            return

        # Save all settings
        self.source_panel.save_to_settings()
        self.table_panel.save_to_settings()
        self.config_panel.save_to_settings()
        self.output_panel.save_to_settings()
        self.settings_manager.save()

        # Log generation start
        self.output_panel.log(f"Starting generation for {table_name}...", "info")
        self.output_panel.log(f"  Days to refresh: {days}", "info")
        self.output_panel.log(f"  Rows per interval: {self.config_panel.get_rows_per_interval()}", "info")
        self.output_panel.log(f"  Measure multiplier: {self.config_panel.get_measure_multiplier()}", "info")
        self.output_panel.log(f"  Output: {self.output_panel.get_output_table_name()}", "info")

        # Placeholder - actual generation will be implemented in Phase 4-6
        self.output_panel.log("Generation not yet implemented (Phase 4-6)", "warning")
        self.show_info("Not Implemented", "Data generation will be implemented in Phase 4-6")

    def show_progress(self, message: str, value: int = 0, maximum: int = 100):
        """Show progress in status bar."""
        self.status_label.setText(message)
        self.progress_bar.setMaximum(maximum)
        self.progress_bar.setValue(value)
        self.progress_bar.setVisible(True)

    def hide_progress(self):
        """Hide progress bar and reset status."""
        self.progress_bar.setVisible(False)

    def show_error(self, title: str, message: str):
        """Show error message dialog."""
        QMessageBox.critical(self, title, message)

    def show_info(self, title: str, message: str):
        """Show info message dialog."""
        QMessageBox.information(self, title, message)

    def closeEvent(self, event):
        """Handle window close - save settings."""
        self.source_panel.save_to_settings()
        self.table_panel.save_to_settings()
        self.config_panel.save_to_settings()
        self.output_panel.save_to_settings()
        self.settings_manager.save()
        event.accept()
