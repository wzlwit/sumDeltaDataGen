import json
import time
from pathlib import Path
from typing import Optional, Any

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
)
from PyQt6.QtCore import pyqtSignal

from src.config.settings import Settings
from src.storage.base import AuthMethod


# Token cache file path
TOKEN_CACHE_PATH = Path.home() / ".sumdatagen" / "fabric_token_cache.json"


class SourcePanel(QWidget):
    """Panel for configuring metadata source (Local, ADLS, or Fabric SQL)."""

    # Signals
    load_requested = pyqtSignal()  # Emitted when Gen Meta clicked
    load_from_file_requested = pyqtSignal(str)  # Emitted when Meta From File clicked (path)
    source_changed = pyqtSignal()  # Emitted when source config changes

    def __init__(self, settings: Settings, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.settings = settings
        self._fabric_credential = None  # Store credential after login
        self._fabric_token = None  # Store token after login
        self._init_ui()
        self._load_from_settings()
        self._load_cached_token()  # Try to load cached token
        self._connect_signals()
        self._auto_connect_if_possible()  # Auto-connect if token and server are available

    def _init_ui(self):
        """Initialize the user interface."""
        layout = QVBoxLayout(self)

        # Source type selection
        source_group = QGroupBox("Source Type")
        source_layout = QHBoxLayout(source_group)

        self.source_button_group = QButtonGroup(self)
        self.local_radio = QRadioButton("Local Folder")
        self.adls_radio = QRadioButton("Azure Data Lake (ADLS)")
        self.fabric_sql_radio = QRadioButton("Fabric SQL Endpoint")
        self.source_button_group.addButton(self.local_radio, 0)
        self.source_button_group.addButton(self.adls_radio, 1)
        self.source_button_group.addButton(self.fabric_sql_radio, 2)

        source_layout.addWidget(self.local_radio)
        source_layout.addWidget(self.adls_radio)
        source_layout.addWidget(self.fabric_sql_radio)
        source_layout.addStretch()
        layout.addWidget(source_group)

        # Path configuration (for Local/ADLS)
        self.path_group = QGroupBox("Source Path")
        path_layout = QHBoxLayout(self.path_group)

        self.path_input = QLineEdit()
        self.path_input.setPlaceholderText("Enter path or ADLS URL...")
        self.browse_button = QPushButton("Browse...")
        self.browse_button.setMaximumWidth(100)

        path_layout.addWidget(self.path_input)
        path_layout.addWidget(self.browse_button)
        layout.addWidget(self.path_group)

        # Fabric SQL Endpoint configuration
        self.fabric_group = QGroupBox("Fabric SQL Endpoint")
        fabric_layout = QFormLayout(self.fabric_group)

        self.sql_server_input = QLineEdit()
        self.sql_server_input.setPlaceholderText("e.g., xxxx.datawarehouse.fabric.microsoft.com")

        self.sql_database_combo = QComboBox()
        self.sql_database_combo.setEditable(False)
        self.sql_database_combo.setPlaceholderText("Connect first...")
        self.sql_database_combo.setEnabled(False)  # Disabled until connected

        self.connect_button = QPushButton("Connect && List Databases")

        fabric_layout.addRow("SQL Server:", self.sql_server_input)
        fabric_layout.addRow("Database:", self.sql_database_combo)
        fabric_layout.addRow("", self.connect_button)

        layout.addWidget(self.fabric_group)

        # Authentication (for ADLS and Fabric SQL)
        self.auth_group = QGroupBox("Authentication")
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

        layout.addWidget(self.auth_group)

        # Action buttons
        button_layout = QHBoxLayout()
        self.load_button = QPushButton("Gen Meta")
        self.load_button.setMinimumHeight(35)
        self.load_from_file_button = QPushButton("Meta From File")
        self.load_from_file_button.setMinimumHeight(35)

        button_layout.addWidget(self.load_button)
        button_layout.addWidget(self.load_from_file_button)
        button_layout.addStretch()
        layout.addLayout(button_layout)

        # Status label
        self.status_label = QLabel("")
        self.status_label.setStyleSheet("color: gray;")
        layout.addWidget(self.status_label)

        layout.addStretch()

        # Initial visibility
        self._update_auth_visibility()

    def _connect_signals(self):
        """Connect internal signals."""
        self.source_button_group.buttonClicked.connect(self._on_source_type_changed)
        self.browse_button.clicked.connect(self._on_browse_clicked)
        self.load_button.clicked.connect(self.load_requested.emit)
        self.load_from_file_button.clicked.connect(self._on_load_from_file_clicked)
        self.auth_method_combo.currentIndexChanged.connect(self._update_auth_fields)
        self.path_input.textChanged.connect(self.source_changed.emit)
        self.connect_button.clicked.connect(self._on_connect_clicked)
        self.sql_database_combo.currentTextChanged.connect(self._on_database_selected)

    def _on_connect_clicked(self):
        """Connect to Fabric SQL and list databases."""
        server = self.sql_server_input.text().strip()
        if not server:
            self.set_status("Please enter SQL server address", is_error=True)
            return

        self.set_status("Connecting to Fabric SQL...")
        self.connect_button.setEnabled(False)

        try:
            import struct
            import pyodbc

            # Check if we have a valid cached token
            if self.is_token_valid():
                remaining = self.get_token_remaining_minutes()
                if self.is_token_expiring_soon():
                    # Warn user and ask to re-login
                    from PyQt6.QtWidgets import QMessageBox
                    reply = QMessageBox.question(
                        self,
                        "Token Expiring Soon",
                        f"Your login token expires in {remaining} minutes.\n\n"
                        "Do you want to re-login now?\n"
                        "(Click 'No' to continue with current token)",
                        QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                        QMessageBox.StandardButton.Yes,
                    )
                    if reply == QMessageBox.StandardButton.Yes:
                        # Force re-login
                        self._fabric_token = None
                    else:
                        self.set_status(f"Using cached token ({remaining} min remaining)...")
                        token = self._fabric_token
                else:
                    self.set_status(f"Using cached token ({remaining} min remaining)...")
                    token = self._fabric_token

            if not self.is_token_valid():
                from azure.identity import InteractiveBrowserCredential
                # Get access token for Azure SQL via browser login
                credential = InteractiveBrowserCredential()
                self.set_status("Opening browser for login...")
                try:
                    token = credential.get_token("https://database.windows.net/.default")
                except Exception as auth_err:
                    self.set_status(f"Login cancelled or failed: {auth_err}", is_error=True)
                    self.connect_button.setEnabled(True)
                    return
                self._fabric_credential = credential
                self._fabric_token = token
                # Save token to cache
                self._save_token_cache(token)

            # Build connection string
            conn_str = (
                f"Driver={{ODBC Driver 17 for SQL Server}};"
                f"Server={server};"
                f"Database=master;"
                f"Encrypt=yes;"
                f"TrustServerCertificate=no;"
            )

            # Encode token in the format required by ODBC Driver 17
            token_bytes = token.token.encode("utf-16-le")
            token_struct = struct.pack(f"<I{len(token_bytes)}s", len(token_bytes), token_bytes)

            # Connect with token
            conn = pyodbc.connect(conn_str, attrs_before={
                1256: token_struct  # SQL_COPT_SS_ACCESS_TOKEN
            })

            # List databases
            cursor = conn.cursor()
            cursor.execute("SELECT name FROM sys.databases WHERE name NOT IN ('master', 'tempdb', 'model', 'msdb')")
            databases = [row[0] for row in cursor.fetchall()]
            conn.close()

            # Enable and update combo box
            self.sql_database_combo.setEnabled(True)
            self.sql_database_combo.clear()
            self.sql_database_combo.addItem("")  # Empty option first
            self.sql_database_combo.addItems(databases)

            # Check if saved database exists in the list
            saved_db = self.settings.fabric_sql_database
            if saved_db and saved_db in databases:
                idx = self.sql_database_combo.findText(saved_db)
                if idx >= 0:
                    self.sql_database_combo.setCurrentIndex(idx)
                    # Enable Gen Meta since we have a valid selection
                    self.load_button.setEnabled(True)
                    self.set_status(f"Connected. Found {len(databases)} databases. '{saved_db}' selected.")
                else:
                    self.sql_database_combo.setCurrentIndex(0)
                    self.load_button.setEnabled(False)
                    self.set_status(f"Connected. Found {len(databases)} databases. Select a database.")
            else:
                # Keep empty selection
                self.sql_database_combo.setCurrentIndex(0)
                self.load_button.setEnabled(False)
                self.set_status(f"Connected. Found {len(databases)} databases. Select a database.")

        except ImportError:
            self.set_status("pyodbc not installed. Run: pip install pyodbc", is_error=True)
        except Exception as e:
            self.set_status(f"Connection failed: {e}", is_error=True)
        finally:
            self.connect_button.setEnabled(True)

    def _on_database_selected(self, database: str):
        """Handle database selection from combo box."""
        if self.fabric_sql_radio.isChecked():
            if database and database.strip():
                self.load_button.setEnabled(True)
                self.set_status(f"Database '{database}' selected. Click 'Gen Meta' to load metadata.")
            else:
                self.load_button.setEnabled(False)

    def _on_load_from_file_clicked(self):
        """Handle Meta From File button click."""
        # Use saved path or default to home
        start_path = self.settings.meta_folder_path or str(Path.home())
        file_path, _ = QFileDialog.getOpenFileName(
            self,
            "Select metadata file",
            start_path,
            "JSON files (*.json);;All files (*.*)",
        )
        if file_path:
            self.load_from_file_requested.emit(file_path)

    def get_fabric_credential(self):
        """Get the stored Fabric credential."""
        return self._fabric_credential

    def get_fabric_token(self):
        """Get the stored Fabric token."""
        return self._fabric_token

    def _load_cached_token(self):
        """Load cached token from file if still valid."""
        try:
            if not TOKEN_CACHE_PATH.exists():
                return

            with open(TOKEN_CACHE_PATH, "r", encoding="utf-8") as f:
                cache = json.load(f)

            # Check if token is still valid (with 5 min buffer)
            expires_on = cache.get("expires_on", 0)
            remaining_sec = expires_on - time.time()

            if remaining_sec > 300:  # 5 min buffer
                # Create a token-like object
                class CachedToken:
                    def __init__(self, token_str: str, exp: float):
                        self.token = token_str
                        self.expires_on = exp

                self._fabric_token = CachedToken(cache["token"], expires_on)

                # Also create credential for potential token refresh
                try:
                    from azure.identity import InteractiveBrowserCredential
                    self._fabric_credential = InteractiveBrowserCredential()
                except Exception:
                    pass

                remaining = int(remaining_sec / 60)
                self.set_status(f"Cached token loaded ({remaining} min remaining)")
        except Exception:
            pass  # Silently fail - user can re-authenticate

    def _save_token_cache(self, token: Any) -> None:
        """Save token to cache file."""
        try:
            TOKEN_CACHE_PATH.parent.mkdir(parents=True, exist_ok=True)

            cache = {
                "token": token.token,
                "expires_on": token.expires_on,
            }

            with open(TOKEN_CACHE_PATH, "w", encoding="utf-8") as f:
                json.dump(cache, f)

            remaining_min = int((token.expires_on - time.time()) / 60)
            self.set_status(f"Token cached (expires in {remaining_min} min)")
        except Exception as e:
            from PyQt6.QtWidgets import QMessageBox
            QMessageBox.warning(self, "Token Cache Error", f"Failed to save token cache:\n{e}")

    def is_token_valid(self) -> bool:
        """Check if stored token is still valid."""
        if self._fabric_token is None:
            return False
        # Check with 5 min buffer
        return time.time() < self._fabric_token.expires_on - 300

    def get_token_remaining_minutes(self) -> int:
        """Get remaining minutes until token expires."""
        if self._fabric_token is None:
            return 0
        remaining = self._fabric_token.expires_on - time.time()
        return max(0, int(remaining / 60))

    def is_token_expiring_soon(self) -> bool:
        """Check if token expires within 10 minutes."""
        return 0 < self.get_token_remaining_minutes() <= 10

    def _auto_connect_if_possible(self):
        """Auto-connect to Fabric SQL if token and server are available."""
        # Only auto-connect if Fabric SQL is selected
        if not self.fabric_sql_radio.isChecked():
            return

        # Check if we have a valid token and server
        server = self.sql_server_input.text().strip()
        if not server or not self.is_token_valid():
            return

        # Auto-connect using cached token
        try:
            import struct
            import pyodbc

            remaining = self.get_token_remaining_minutes()
            self.set_status(f"Auto-connecting with cached token ({remaining} min remaining)...")

            # Build connection string
            conn_str = (
                f"Driver={{ODBC Driver 17 for SQL Server}};"
                f"Server={server};"
                f"Database=master;"
                f"Encrypt=yes;"
                f"TrustServerCertificate=no;"
            )

            # Encode token
            token_bytes = self._fabric_token.token.encode("utf-16-le")
            token_struct = struct.pack(f"<I{len(token_bytes)}s", len(token_bytes), token_bytes)

            # Connect
            conn = pyodbc.connect(conn_str, attrs_before={
                1256: token_struct  # SQL_COPT_SS_ACCESS_TOKEN
            })

            # List databases
            cursor = conn.cursor()
            cursor.execute("SELECT name FROM sys.databases WHERE name NOT IN ('master', 'tempdb', 'model', 'msdb')")
            databases = [row[0] for row in cursor.fetchall()]
            conn.close()

            # Enable and update combo box
            self.sql_database_combo.setEnabled(True)
            self.sql_database_combo.clear()
            self.sql_database_combo.addItem("")  # Empty option first
            self.sql_database_combo.addItems(databases)

            # Restore saved database selection
            saved_db = self.settings.fabric_sql_database
            if saved_db and saved_db in databases:
                idx = self.sql_database_combo.findText(saved_db)
                if idx >= 0:
                    self.sql_database_combo.setCurrentIndex(idx)
                    self.load_button.setEnabled(True)
                    self.set_status(f"Auto-connected. '{saved_db}' restored ({remaining} min remaining)")
            else:
                self.set_status(f"Auto-connected. {len(databases)} databases found ({remaining} min remaining)")

        except Exception as e:
            self.set_status(f"Auto-connect failed: {e}", is_error=True)

    def _on_source_type_changed(self):
        """Handle source type radio button change."""
        self._update_visibility()
        self.source_changed.emit()

    def _update_visibility(self):
        """Show/hide sections based on source type."""
        is_local = self.local_radio.isChecked()
        is_adls = self.adls_radio.isChecked()
        is_fabric = self.fabric_sql_radio.isChecked()

        # Path group for Local/ADLS
        self.path_group.setVisible(is_local or is_adls)
        self.browse_button.setEnabled(is_local)

        # Fabric SQL group
        self.fabric_group.setVisible(is_fabric)

        # Auth group for ADLS (Fabric uses Azure CLI by default)
        self.auth_group.setVisible(is_adls)

        # Gen Meta button and database combo state based on source type
        if is_fabric:
            # For Fabric SQL: database combo disabled until connected
            has_connection = self._fabric_token is not None
            self.sql_database_combo.setEnabled(has_connection)

            # Gen Meta disabled until connected and database selected
            has_database = bool(self.sql_database_combo.currentText().strip())
            self.load_button.setEnabled(has_connection and has_database)
        else:
            # For Local/ADLS: enabled (path validation happens on click)
            self.load_button.setEnabled(True)

    def _update_auth_visibility(self):
        """Alias for backwards compatibility."""
        self._update_visibility()

    def _update_auth_fields(self):
        """Show/hide auth fields based on selected method."""
        method = self.auth_method_combo.currentIndex()
        # 0 = Default Credential, 1 = Account Key, 2 = SAS Token
        self.account_key_input.setVisible(method == 1)
        self.sas_token_input.setVisible(method == 2)
        # Account name needed for key and SAS
        self.account_name_input.setVisible(method in (1, 2))

    def _on_browse_clicked(self):
        """Open folder browser dialog."""
        folder = QFileDialog.getExistingDirectory(
            self,
            "Select Delta Tables Folder",
            self.path_input.text() or str(Path.home()),
        )
        if folder:
            self.path_input.setText(folder)

    def _load_from_settings(self):
        """Load values from settings."""
        if self.settings.source_type == "adls":
            self.adls_radio.setChecked(True)
        elif self.settings.source_type == "fabric_sql":
            self.fabric_sql_radio.setChecked(True)
        else:
            self.local_radio.setChecked(True)

        self.path_input.setText(self.settings.source_path)

        # Fabric SQL settings - only load server, not database (requires connection first)
        if hasattr(self.settings, 'fabric_sql_server'):
            self.sql_server_input.setText(self.settings.fabric_sql_server or "")
        # Don't pre-populate database - it will be set after Connect & List Databases

        # Auth settings
        method_map = {
            "none": 0,
            "default_credential": 0,
            "account_key": 1,
            "sas_token": 2,
        }
        self.auth_method_combo.setCurrentIndex(
            method_map.get(self.settings.input_auth_method, 0)
        )
        self.account_name_input.setText(self.settings.input_account_name)
        self.account_key_input.setText(self.settings.input_account_key)
        self.sas_token_input.setText(self.settings.input_sas_token)

        self._update_visibility()
        self._update_auth_fields()

    def save_to_settings(self) -> Settings:
        """Save current values to settings."""
        if self.adls_radio.isChecked():
            self.settings.source_type = "adls"
        elif self.fabric_sql_radio.isChecked():
            self.settings.source_type = "fabric_sql"
        else:
            self.settings.source_type = "local"

        self.settings.source_path = self.path_input.text()

        # Fabric SQL settings
        self.settings.fabric_sql_server = self.sql_server_input.text()
        self.settings.fabric_sql_database = self.sql_database_combo.currentText()

        method_idx = self.auth_method_combo.currentIndex()
        method_map = {0: "default_credential", 1: "account_key", 2: "sas_token"}
        self.settings.input_auth_method = method_map.get(method_idx, "none")

        self.settings.input_account_name = self.account_name_input.text()
        self.settings.input_account_key = self.account_key_input.text()
        self.settings.input_sas_token = self.sas_token_input.text()

        return self.settings

    def get_source_path(self) -> str:
        """Get the current source path."""
        if self.fabric_sql_radio.isChecked():
            return f"fabric://{self.sql_server_input.text()}/{self.sql_database_combo.currentText()}"
        return self.path_input.text()

    def is_adls(self) -> bool:
        """Check if ADLS source is selected."""
        return self.adls_radio.isChecked()

    def is_fabric_sql(self) -> bool:
        """Check if Fabric SQL source is selected."""
        return self.fabric_sql_radio.isChecked()

    def get_fabric_sql_config(self) -> tuple[str, str]:
        """Get Fabric SQL server and database.

        Returns:
            Tuple of (server, database).
        """
        return self.sql_server_input.text(), self.sql_database_combo.currentText()

    def set_status(self, message: str, is_error: bool = False):
        """Set status message."""
        color = "red" if is_error else "green"
        self.status_label.setStyleSheet(f"color: {color};")
        self.status_label.setText(message)

    def set_loading(self, loading: bool):
        """Enable/disable controls during loading."""
        self.load_button.setEnabled(not loading)
        self.load_from_file_button.setEnabled(not loading)
        self.path_input.setEnabled(not loading)
        self.browse_button.setEnabled(not loading and self.local_radio.isChecked())
        self.sql_server_input.setEnabled(not loading)
        self.sql_database_combo.setEnabled(not loading)
        self.connect_button.setEnabled(not loading)

    def set_metadata_loaded(self, loaded: bool):
        """Set metadata loaded state."""
        self._has_metadata = loaded
