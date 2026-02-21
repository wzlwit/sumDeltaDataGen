from typing import Optional

import polars as pl

from src.storage.base import StorageBase, TableInfo
from src.services.schema_analyzer import SchemaAnalyzer, TableSchema, ColumnRole


class DimLoader:
    """Loads distinct dimension values from dim tables into memory."""

    def __init__(self, storage: StorageBase, schema_analyzer: Optional[SchemaAnalyzer] = None):
        self.storage = storage
        self.schema_analyzer = schema_analyzer or SchemaAnalyzer(storage)
        self._dim_values: dict[str, dict[str, list]] = {}  # {table_name: {column: [values]}}

    def load_dim_values(
        self,
        table_info: TableInfo,
        schema: Optional[TableSchema] = None,
    ) -> dict[str, list]:
        """Load distinct values for key/dim columns from a dim table.

        Args:
            table_info: TableInfo for the dim table
            schema: Optional pre-analyzed schema (will analyze if not provided)

        Returns:
            Dictionary mapping column names to lists of distinct values.
        """
        if schema is None:
            schema = self.schema_analyzer.analyze_table(table_info)

        # Get key and dim columns
        target_columns = schema.get_key_columns() + schema.get_dim_columns()

        if not target_columns:
            return {}

        # Read only the needed columns
        df = self.storage.read_delta(table_info.path, columns=target_columns)

        # Extract distinct values for each column
        dim_values = {}
        for col in target_columns:
            distinct = df.select(pl.col(col)).unique().to_series().to_list()
            # Filter out None values
            dim_values[col] = [v for v in distinct if v is not None]

        self._dim_values[table_info.name] = dim_values
        return dim_values

    def load_all_dim_tables(
        self,
        dim_tables: list[TableInfo],
        schemas: Optional[dict[str, TableSchema]] = None,
    ) -> dict[str, dict[str, list]]:
        """Load distinct values from all dim tables.

        Args:
            dim_tables: List of dim table TableInfo objects
            schemas: Optional dict of pre-analyzed schemas

        Returns:
            Nested dict: {table_name: {column_name: [values]}}.
        """
        schemas = schemas or {}

        for table in dim_tables:
            schema = schemas.get(table.name)
            self.load_dim_values(table, schema)

        return self._dim_values

    def get_dim_values(self, table_name: str) -> Optional[dict[str, list]]:
        """Get cached dim values for a table.

        Args:
            table_name: Name of the dim table

        Returns:
            Dict of column values if loaded, None otherwise.
        """
        return self._dim_values.get(table_name)

    def get_all_dim_values(self) -> dict[str, dict[str, list]]:
        """Get all cached dim values."""
        return self._dim_values

    def get_combined_dim_values(self) -> dict[str, list]:
        """Get combined dim values across all tables.

        If the same column appears in multiple tables, values are merged.

        Returns:
            Dict mapping column names to combined distinct values.
        """
        combined = {}
        for table_values in self._dim_values.values():
            for col, values in table_values.items():
                if col in combined:
                    # Merge and dedupe
                    existing = set(combined[col])
                    existing.update(values)
                    combined[col] = list(existing)
                else:
                    combined[col] = list(values)
        return combined

    def clear_cache(self):
        """Clear cached dim values."""
        self._dim_values.clear()

    def get_value_counts(self) -> dict[str, dict[str, int]]:
        """Get count of distinct values per column per table.

        Returns:
            Nested dict: {table_name: {column_name: count}}.
        """
        return {
            table: {col: len(vals) for col, vals in columns.items()}
            for table, columns in self._dim_values.items()
        }
