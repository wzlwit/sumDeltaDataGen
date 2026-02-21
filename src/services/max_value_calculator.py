from typing import Optional

import polars as pl

from src.storage.base import StorageBase, TableInfo
from src.services.schema_analyzer import SchemaAnalyzer, TableSchema, ColumnRole


class MaxValueCalculator:
    """Calculates maximum values for measure columns in sum tables."""

    def __init__(self, storage: StorageBase, schema_analyzer: Optional[SchemaAnalyzer] = None):
        self.storage = storage
        self.schema_analyzer = schema_analyzer or SchemaAnalyzer(storage)
        self._max_values: dict[str, dict[str, float]] = {}  # {table_name: {column: max_value}}

    def calculate_max_values(
        self,
        table_info: TableInfo,
        schema: Optional[TableSchema] = None,
    ) -> dict[str, float]:
        """Calculate max values for all measure columns in a sum table.

        Args:
            table_info: TableInfo for the sum table
            schema: Optional pre-analyzed schema (will analyze if not provided)

        Returns:
            Dictionary mapping measure column names to their max values.
        """
        if schema is None:
            schema = self.schema_analyzer.analyze_table(table_info)

        measure_columns = schema.get_measure_columns()

        if not measure_columns:
            return {}

        # Read only measure columns
        df = self.storage.read_delta(table_info.path, columns=measure_columns)

        # Calculate max for each measure column
        max_values = {}
        for col in measure_columns:
            max_val = df.select(pl.col(col).max()).item()
            if max_val is not None:
                max_values[col] = float(max_val)
            else:
                max_values[col] = 0.0

        self._max_values[table_info.name] = max_values
        return max_values

    def calculate_for_multiple(
        self,
        sum_tables: list[TableInfo],
        schemas: Optional[dict[str, TableSchema]] = None,
    ) -> dict[str, dict[str, float]]:
        """Calculate max values for multiple sum tables.

        Args:
            sum_tables: List of sum table TableInfo objects
            schemas: Optional dict of pre-analyzed schemas

        Returns:
            Nested dict: {table_name: {column_name: max_value}}.
        """
        schemas = schemas or {}

        for table in sum_tables:
            schema = schemas.get(table.name)
            self.calculate_max_values(table, schema)

        return self._max_values

    def get_max_values(self, table_name: str) -> Optional[dict[str, float]]:
        """Get cached max values for a table.

        Args:
            table_name: Name of the sum table

        Returns:
            Dict of max values if calculated, None otherwise.
        """
        return self._max_values.get(table_name)

    def get_all_max_values(self) -> dict[str, dict[str, float]]:
        """Get all cached max values."""
        return self._max_values

    def clear_cache(self):
        """Clear cached max values."""
        self._max_values.clear()

    def get_summary(self) -> dict[str, dict[str, dict]]:
        """Get summary statistics for cached max values.

        Returns:
            Nested dict with table and column statistics.
        """
        summary = {}
        for table, columns in self._max_values.items():
            summary[table] = {
                "column_count": len(columns),
                "columns": {
                    col: {"max": val}
                    for col, val in columns.items()
                },
            }
        return summary
