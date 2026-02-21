from dataclasses import dataclass, field
from enum import Enum
from typing import Optional

from src.storage.base import StorageBase, TableInfo


class ColumnRole(Enum):
    """Role classification for columns."""
    KEY = "key"           # Primary/foreign key columns (typically strings)
    DIM = "dim"           # Dimension columns (categorical strings)
    DATE = "date"         # Date columns
    TIME = "time"         # Time/timestamp columns
    MEASURE = "measure"   # Numeric measure columns
    UNKNOWN = "unknown"   # Unclassified


@dataclass
class ColumnInfo:
    """Information about a single column."""
    name: str
    dtype: str
    role: ColumnRole
    nullable: bool = True


@dataclass
class TableSchema:
    """Schema information for a Delta table."""
    table_name: str
    table_type: str  # "dim" or "sum"
    columns: list[ColumnInfo] = field(default_factory=list)
    has_data: bool = True  # False if table folder exists but has no Delta data

    def get_columns_by_role(self, role: ColumnRole) -> list[ColumnInfo]:
        """Get all columns with a specific role."""
        return [c for c in self.columns if c.role == role]

    def get_key_columns(self) -> list[str]:
        """Get names of key columns."""
        return [c.name for c in self.columns if c.role == ColumnRole.KEY]

    def get_dim_columns(self) -> list[str]:
        """Get names of dimension columns."""
        return [c.name for c in self.columns if c.role == ColumnRole.DIM]

    def get_measure_columns(self) -> list[str]:
        """Get names of measure columns."""
        return [c.name for c in self.columns if c.role == ColumnRole.MEASURE]

    def get_date_columns(self) -> list[str]:
        """Get names of date columns."""
        return [c.name for c in self.columns if c.role == ColumnRole.DATE]

    def get_time_columns(self) -> list[str]:
        """Get names of time columns."""
        return [c.name for c in self.columns if c.role == ColumnRole.TIME]

    def to_dict(self) -> dict:
        """Convert to dictionary for JSON serialization."""
        return {
            "table_name": self.table_name,
            "table_type": self.table_type,
            "has_data": self.has_data,
            "columns": [
                {
                    "name": c.name,
                    "dtype": c.dtype,
                    "role": c.role.value,
                    "nullable": c.nullable,
                }
                for c in self.columns
            ],
        }

    @classmethod
    def from_dict(cls, data: dict) -> "TableSchema":
        """Create from dictionary (JSON deserialization)."""
        columns = [
            ColumnInfo(
                name=c["name"],
                dtype=c["dtype"],
                role=ColumnRole(c["role"]),
                nullable=c.get("nullable", True),
            )
            for c in data.get("columns", [])
        ]
        return cls(
            table_name=data["table_name"],
            table_type=data["table_type"],
            columns=columns,
            has_data=data.get("has_data", True),
        )


class SchemaAnalyzer:
    """Analyzes Delta table schemas and classifies column roles."""

    # Type patterns for role classification
    STRING_TYPES = {"string", "utf8", "large_string"}
    INTEGER_TYPES = {"int8", "int16", "int32", "int64", "uint8", "uint16", "uint32", "uint64", "long", "int", "short", "byte"}
    FLOAT_TYPES = {"float", "double", "float32", "float64", "decimal"}
    DATE_TYPES = {"date", "date32", "date64"}
    TIME_TYPES = {"timestamp", "timestamp[us]", "timestamp[ns]", "timestamp[ms]", "time", "time32", "time64"}

    # Name patterns for role hints
    KEY_NAME_PATTERNS = {"id", "key", "code", "pk", "fk"}
    DATE_NAME_PATTERNS = {"date", "dateid", "day", "month", "year"}
    TIME_NAME_PATTERNS = {"time", "timestamp", "datetime", "created", "updated", "processtime"}
    MEASURE_NAME_PATTERNS = {"count", "total", "sum", "avg", "average", "min", "max", "amount", "quantity", "score", "value", "revenue", "cost", "price"}

    def __init__(self, storage: StorageBase):
        self.storage = storage

    def analyze_table(self, table_info: TableInfo) -> TableSchema:
        """Analyze a table's schema and classify column roles.

        Args:
            table_info: TableInfo with table name and path

        Returns:
            TableSchema with classified columns. If table has no data,
            returns schema with has_data=False.
        """
        try:
            raw_schema = self.storage.get_schema(table_info.path)
        except Exception:
            # Table folder exists but has no Delta data yet
            return TableSchema(
                table_name=table_info.name,
                table_type=table_info.table_type,
                columns=[],
                has_data=False,
            )

        columns = []
        for col_name, col_type in raw_schema.items():
            role = self._classify_column(col_name, col_type, table_info.table_type)
            columns.append(ColumnInfo(
                name=col_name,
                dtype=col_type,
                role=role,
            ))

        return TableSchema(
            table_name=table_info.name,
            table_type=table_info.table_type,
            columns=columns,
        )

    def _classify_column(self, name: str, dtype: str, table_type: str) -> ColumnRole:
        """Classify a column's role based on name and type.

        Args:
            name: Column name
            dtype: Column data type string
            table_type: "dim" or "sum"

        Returns:
            ColumnRole enum value.
        """
        name_lower = name.lower()
        dtype_lower = dtype.lower()

        # Check for date types first (by type)
        if any(dt in dtype_lower for dt in self.DATE_TYPES):
            return ColumnRole.DATE

        # Check for timestamp/time types
        if any(tt in dtype_lower for tt in self.TIME_TYPES):
            return ColumnRole.TIME

        # Check name patterns for date (even if stored as int like DateId)
        if any(p in name_lower for p in self.DATE_NAME_PATTERNS):
            # DateId is typically an integer date key
            if "id" in name_lower:
                return ColumnRole.KEY
            return ColumnRole.DATE

        # Check for time granularity bucket columns like sum_hour, aggr_min, aggr_15min
        # These are dimension columns (time buckets), not measures
        if self._is_time_granularity_column(name_lower):
            return ColumnRole.TIME

        # Check for measure name patterns (count, total, sum, etc.) with numeric types
        # These are measures regardless of table type
        # IMPORTANT: This must be checked BEFORE TIME name patterns, because columns like
        # "total_handle_time_minutes" should be MEASURE (has "total" + numeric type),
        # not TIME (just because it contains "time")
        if any(nt in dtype_lower for nt in self.INTEGER_TYPES | self.FLOAT_TYPES):
            if any(p in name_lower for p in self.MEASURE_NAME_PATTERNS):
                return ColumnRole.MEASURE

        # Check name patterns for time (only if not already classified as measure)
        if any(p in name_lower for p in self.TIME_NAME_PATTERNS):
            return ColumnRole.TIME

        # Check for numeric types -> measure (for sum tables)
        if table_type == "sum":
            if any(nt in dtype_lower for nt in self.INTEGER_TYPES | self.FLOAT_TYPES):
                # But not if it looks like a key
                if any(p in name_lower for p in self.KEY_NAME_PATTERNS):
                    return ColumnRole.KEY
                return ColumnRole.MEASURE

        # Check for string types
        if any(st in dtype_lower for st in self.STRING_TYPES):
            # Check if it's a key column by name
            if any(p in name_lower for p in self.KEY_NAME_PATTERNS):
                return ColumnRole.KEY
            return ColumnRole.DIM

        # For dim tables, integers that look like keys
        if table_type == "dim":
            if any(nt in dtype_lower for nt in self.INTEGER_TYPES):
                if any(p in name_lower for p in self.KEY_NAME_PATTERNS):
                    return ColumnRole.KEY
                return ColumnRole.DIM

        return ColumnRole.UNKNOWN

    def _is_time_granularity_column(self, name_lower: str) -> bool:
        """Check if column is a time granularity bucket (not a measure).

        Matches patterns like: sum_hour, aggr_min, aggr_15min, sum_minute
        These are time bucket identifiers, not numeric measures.
        """
        import re
        # Pattern: starts with sum/aggr and contains hour/min
        if re.match(r'^(sum|aggr)', name_lower):
            if re.search(r'(hour|min)', name_lower):
                return True
        return False

    def analyze_multiple(self, tables: list[TableInfo]) -> dict[str, TableSchema]:
        """Analyze multiple tables.

        Args:
            tables: List of TableInfo objects

        Returns:
            Dictionary mapping table names to TableSchema objects.
        """
        return {t.name: self.analyze_table(t) for t in tables}
