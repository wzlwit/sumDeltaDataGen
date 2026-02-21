import json
from dataclasses import dataclass, field, asdict
from datetime import date
from pathlib import Path
from typing import Optional

from src.storage.base import StorageType, AuthMethod


@dataclass
class Settings:
    """Application settings with persistence."""

    # Metadata source
    source_type: str = "local"  # "local" or "adls"
    source_path: str = ""

    # Input authentication
    input_auth_method: str = "none"  # "none", "default_credential", "account_key", "sas_token"
    input_account_name: str = ""
    input_account_key: str = ""
    input_sas_token: str = ""

    # Output destination
    output_type: str = "local"
    output_path: str = ""

    # Output authentication
    output_auth_method: str = "none"
    output_account_name: str = ""
    output_account_key: str = ""
    output_sas_token: str = ""

    # Fabric SQL Endpoint
    fabric_sql_server: str = ""
    fabric_sql_database: str = ""

    # Selected sum table
    selected_sum_table: str = ""

    # Meta folder path (for Save Meta / Meta From File)
    meta_folder_path: str = ""

    # Time range
    start_date: str = "2024-01-01"
    end_date: str = ""  # Empty means today

    # Generation settings
    days_to_refresh: int = 7
    day_selection_mode: str = "random"  # "random" or "last_x"
    rows_per_interval: int = 10
    measure_multiplier: float = 1.0

    # Partition strategy
    partition_columns: list[str] = field(default_factory=lambda: ["DateId"])

    def get_end_date(self) -> date:
        """Get end date, defaulting to today if empty."""
        if self.end_date:
            return date.fromisoformat(self.end_date)
        return date.today()

    def get_start_date(self) -> date:
        """Get start date."""
        return date.fromisoformat(self.start_date)


class SettingsManager:
    """Manages loading and saving settings to JSON."""

    DEFAULT_PATH = Path("config/app_settings.json")

    def __init__(self, settings_path: Optional[Path] = None):
        self.settings_path = settings_path or self.DEFAULT_PATH
        self._settings: Optional[Settings] = None

    @property
    def settings(self) -> Settings:
        """Get current settings, loading from file if needed."""
        if self._settings is None:
            self._settings = self.load()
        return self._settings

    def load(self) -> Settings:
        """Load settings from JSON file."""
        if not self.settings_path.exists():
            return Settings()

        try:
            with open(self.settings_path, "r", encoding="utf-8") as f:
                data = json.load(f)

            # Handle partition_columns which may not exist in older files
            if "partition_columns" not in data:
                data["partition_columns"] = ["DateId"]

            return Settings(**data)
        except (json.JSONDecodeError, TypeError, KeyError):
            return Settings()

    def save(self, settings: Optional[Settings] = None) -> None:
        """Save settings to JSON file."""
        if settings is not None:
            self._settings = settings

        if self._settings is None:
            return

        # Ensure directory exists
        self.settings_path.parent.mkdir(parents=True, exist_ok=True)

        with open(self.settings_path, "w", encoding="utf-8") as f:
            json.dump(asdict(self._settings), f, indent=2)

    def update(self, **kwargs) -> Settings:
        """Update specific settings fields."""
        current = self.settings
        for key, value in kwargs.items():
            if hasattr(current, key):
                setattr(current, key, value)
        self.save(current)
        return current

    def reset(self) -> Settings:
        """Reset settings to defaults."""
        self._settings = Settings()
        self.save()
        return self._settings
