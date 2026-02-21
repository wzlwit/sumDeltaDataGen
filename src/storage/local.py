from pathlib import Path
from typing import Optional

import polars as pl
from deltalake import DeltaTable, write_deltalake

from .base import StorageBase, TableInfo, AuthConfig


class LocalStorage(StorageBase):
    """Local filesystem storage backend."""

    def __init__(self, base_path: str, auth_config: Optional[AuthConfig] = None):
        super().__init__(base_path, auth_config)
        self._base = Path(base_path)

    def list_tables(self, prefix: Optional[str] = None) -> list[TableInfo]:
        """List Delta tables in the local directory.

        Detects tables by:
        1. Folder naming pattern (sum_, dim_, aggr_, etc.)
        2. Or presence of _delta_log folder
        """
        tables = []
        if not self._base.exists():
            return tables

        for item in self._base.iterdir():
            if not item.is_dir():
                continue

            name = item.name

            # Determine table type from name
            table_type = self.detect_table_type(name)

            # Skip if doesn't match any known pattern AND has no _delta_log
            has_delta_log = (item / "_delta_log").exists()
            if table_type == "unknown" and not has_delta_log:
                continue

            if prefix and not name.startswith(prefix):
                continue

            tables.append(TableInfo(
                name=name,
                path=str(item),
                table_type=table_type,
            ))

        return sorted(tables, key=lambda t: t.name)

    def read_delta(self, table_path: str, columns: Optional[list[str]] = None, limit: Optional[int] = None) -> pl.DataFrame:
        """Read a Delta table into a Polars DataFrame."""
        full_path = self._resolve_path(table_path)
        dt = DeltaTable(str(full_path))

        if columns:
            df = pl.from_arrow(dt.to_pyarrow_table(columns=columns))
        else:
            df = pl.from_arrow(dt.to_pyarrow_table())

        # Apply limit if specified
        if limit:
            df = df.head(limit)

        return df

    def write_delta(
        self,
        df: pl.DataFrame,
        table_path: str,
        partition_by: Optional[list[str]] = None,
        mode: str = "overwrite",
    ) -> None:
        """Write a Polars DataFrame to a Delta table."""
        full_path = self._resolve_path(table_path)
        full_path.parent.mkdir(parents=True, exist_ok=True)

        write_deltalake(
            str(full_path),
            df.to_arrow(),
            partition_by=partition_by,
            mode=mode,
        )

    def exists(self, path: str) -> bool:
        """Check if a path exists."""
        full_path = self._resolve_path(path)
        return full_path.exists()

    def get_schema(self, table_path: str) -> dict:
        """Get the schema of a Delta table."""
        full_path = self._resolve_path(table_path)
        dt = DeltaTable(str(full_path))
        schema = dt.schema()

        return {field.name: str(field.type) for field in schema.fields}

    def _resolve_path(self, path: str) -> Path:
        """Resolve a path relative to base_path."""
        p = Path(path)
        if p.is_absolute():
            return p
        return self._base / path
