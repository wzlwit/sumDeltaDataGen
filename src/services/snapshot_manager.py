import json
from pathlib import Path
from typing import Optional
from datetime import datetime

from src.services.schema_analyzer import TableSchema


class SnapshotManager:
    """Manages JSON snapshots of metadata (schemas and max values)."""

    def __init__(self, config_dir: Path = Path("config")):
        self.config_dir = config_dir
        self.schemas_dir = config_dir / "schemas"
        self.max_values_dir = config_dir

    def _ensure_dirs(self):
        """Ensure config directories exist."""
        self.schemas_dir.mkdir(parents=True, exist_ok=True)
        self.max_values_dir.mkdir(parents=True, exist_ok=True)

    # --- Schema Snapshots ---

    def save_schema(self, schema: TableSchema) -> Path:
        """Save a table schema to JSON.

        Args:
            schema: TableSchema to save

        Returns:
            Path to the saved file.
        """
        self._ensure_dirs()
        filepath = self.schemas_dir / f"{schema.table_name}.json"

        data = schema.to_dict()
        data["_saved_at"] = datetime.now().isoformat()

        with open(filepath, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2)

        return filepath

    def load_schema(self, table_name: str) -> Optional[TableSchema]:
        """Load a table schema from JSON.

        Args:
            table_name: Name of the table

        Returns:
            TableSchema if file exists, None otherwise.
        """
        filepath = self.schemas_dir / f"{table_name}.json"

        if not filepath.exists():
            return None

        try:
            with open(filepath, "r", encoding="utf-8") as f:
                data = json.load(f)
            return TableSchema.from_dict(data)
        except (json.JSONDecodeError, KeyError, ValueError):
            return None

    def save_all_schemas(self, schemas: dict[str, TableSchema]) -> list[Path]:
        """Save multiple schemas.

        Args:
            schemas: Dict mapping table names to TableSchema objects

        Returns:
            List of saved file paths.
        """
        return [self.save_schema(schema) for schema in schemas.values()]

    def load_all_schemas(self) -> dict[str, TableSchema]:
        """Load all saved schemas.

        Returns:
            Dict mapping table names to TableSchema objects.
        """
        schemas = {}
        if not self.schemas_dir.exists():
            return schemas

        for filepath in self.schemas_dir.glob("*.json"):
            table_name = filepath.stem
            schema = self.load_schema(table_name)
            if schema:
                schemas[table_name] = schema

        return schemas

    # --- Max Value Snapshots ---

    def save_max_values(self, table_name: str, max_values: dict[str, float]) -> Path:
        """Save max values for a sum table.

        Args:
            table_name: Name of the sum table
            max_values: Dict mapping column names to max values

        Returns:
            Path to the saved file.
        """
        self._ensure_dirs()
        filepath = self.max_values_dir / f"max_{table_name}.json"

        data = {
            "table_name": table_name,
            "max_values": max_values,
            "_saved_at": datetime.now().isoformat(),
        }

        with open(filepath, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2)

        return filepath

    def load_max_values(self, table_name: str) -> Optional[dict[str, float]]:
        """Load max values for a sum table.

        Args:
            table_name: Name of the sum table

        Returns:
            Dict of max values if file exists, None otherwise.
        """
        filepath = self.max_values_dir / f"max_{table_name}.json"

        if not filepath.exists():
            return None

        try:
            with open(filepath, "r", encoding="utf-8") as f:
                data = json.load(f)
            return data.get("max_values", {})
        except (json.JSONDecodeError, KeyError):
            return None

    def save_all_max_values(self, max_values: dict[str, dict[str, float]]) -> list[Path]:
        """Save max values for multiple tables.

        Args:
            max_values: Nested dict {table_name: {column: value}}

        Returns:
            List of saved file paths.
        """
        paths = []
        for table_name, values in max_values.items():
            paths.append(self.save_max_values(table_name, values))
        return paths

    def load_all_max_values(self) -> dict[str, dict[str, float]]:
        """Load all saved max values.

        Returns:
            Nested dict {table_name: {column: value}}.
        """
        max_values = {}
        if not self.max_values_dir.exists():
            return max_values

        for filepath in self.max_values_dir.glob("max_*.json"):
            # Extract table name from filename (max_tablename.json -> tablename)
            table_name = filepath.stem[4:]  # Remove "max_" prefix
            values = self.load_max_values(table_name)
            if values:
                max_values[table_name] = values

        return max_values

    # --- Utility Methods ---

    def delete_schema(self, table_name: str) -> bool:
        """Delete a schema snapshot.

        Args:
            table_name: Name of the table

        Returns:
            True if deleted, False if not found.
        """
        filepath = self.schemas_dir / f"{table_name}.json"
        if filepath.exists():
            filepath.unlink()
            return True
        return False

    def delete_max_values(self, table_name: str) -> bool:
        """Delete a max values snapshot.

        Args:
            table_name: Name of the table

        Returns:
            True if deleted, False if not found.
        """
        filepath = self.max_values_dir / f"max_{table_name}.json"
        if filepath.exists():
            filepath.unlink()
            return True
        return False

    def clear_all(self):
        """Delete all snapshots."""
        if self.schemas_dir.exists():
            for f in self.schemas_dir.glob("*.json"):
                f.unlink()

        for f in self.max_values_dir.glob("max_*.json"):
            f.unlink()

    def get_snapshot_info(self) -> dict:
        """Get info about existing snapshots.

        Returns:
            Dict with counts and lists of saved snapshots.
        """
        schema_files = list(self.schemas_dir.glob("*.json")) if self.schemas_dir.exists() else []
        max_files = list(self.max_values_dir.glob("max_*.json"))

        return {
            "schemas": {
                "count": len(schema_files),
                "tables": [f.stem for f in schema_files],
            },
            "max_values": {
                "count": len(max_files),
                "tables": [f.stem[4:] for f in max_files],
            },
        }
