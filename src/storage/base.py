from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Optional

import polars as pl


class StorageType(Enum):
    LOCAL = "local"
    ADLS = "adls"
    FABRIC_SQL = "fabric_sql"


class AuthMethod(Enum):
    NONE = "none"
    DEFAULT_CREDENTIAL = "default_credential"
    ACCOUNT_KEY = "account_key"
    SAS_TOKEN = "sas_token"


@dataclass
class AuthConfig:
    method: AuthMethod = AuthMethod.NONE
    account_name: Optional[str] = None
    account_key: Optional[str] = None
    sas_token: Optional[str] = None
    container_name: Optional[str] = None


@dataclass
class TableInfo:
    name: str
    path: str
    table_type: str  # "dim" or "sum"


class StorageBase(ABC):
    """Abstract base class for storage backends."""

    # Keywords for detecting table types (case-insensitive substring match)
    SUM_KEYWORDS = ("sum", "aggr", "fact")
    DIM_KEYWORDS = ("dim", "lookup", "ref")

    def __init__(self, base_path: str, auth_config: Optional[AuthConfig] = None):
        self.base_path = base_path
        self.auth_config = auth_config or AuthConfig()

    @classmethod
    def detect_table_type(cls, name: str) -> str:
        """Detect table type from name (case-insensitive substring match).

        Args:
            name: Table or folder name

        Returns:
            "sum", "dim", or "unknown"
        """
        name_lower = name.lower()

        # Check for sum/aggregation keywords
        for keyword in cls.SUM_KEYWORDS:
            if keyword in name_lower:
                return "sum"

        # Check for dimension keywords
        for keyword in cls.DIM_KEYWORDS:
            if keyword in name_lower:
                return "dim"

        return "unknown"

    @abstractmethod
    def list_tables(self, prefix: Optional[str] = None) -> list[TableInfo]:
        """List Delta tables in the storage location.

        Args:
            prefix: Optional prefix to filter tables (e.g., "dim_" or "sum_")

        Returns:
            List of TableInfo objects for discovered tables.
        """
        pass

    @abstractmethod
    def read_delta(self, table_path: str, columns: Optional[list[str]] = None, limit: Optional[int] = None) -> pl.DataFrame:
        """Read a Delta table into a Polars DataFrame.

        Args:
            table_path: Path to the Delta table (relative to base_path)
            columns: Optional list of columns to read
            limit: Optional maximum number of rows to read

        Returns:
            Polars DataFrame with the table data.
        """
        pass

    @abstractmethod
    def write_delta(
        self,
        df: pl.DataFrame,
        table_path: str,
        partition_by: Optional[list[str]] = None,
        mode: str = "overwrite",
    ) -> None:
        """Write a Polars DataFrame to a Delta table.

        Args:
            df: Polars DataFrame to write
            table_path: Path for the Delta table (relative to base_path)
            partition_by: Optional list of columns to partition by
            mode: Write mode ("overwrite", "append", "error")
        """
        pass

    @abstractmethod
    def exists(self, path: str) -> bool:
        """Check if a path exists in storage.

        Args:
            path: Path to check (relative to base_path)

        Returns:
            True if the path exists.
        """
        pass

    @abstractmethod
    def get_schema(self, table_path: str) -> dict:
        """Get the schema of a Delta table.

        Args:
            table_path: Path to the Delta table

        Returns:
            Dictionary with column names as keys and types as values.
        """
        pass

    @staticmethod
    def detect_storage_type(path: str) -> StorageType:
        """Auto-detect storage type from path.

        Args:
            path: Storage path

        Returns:
            StorageType enum value.
        """
        path_lower = path.lower()
        if path_lower.startswith("fabric://"):
            return StorageType.FABRIC_SQL
        if path_lower.startswith("abfss://") or path_lower.startswith("abfs://"):
            return StorageType.ADLS
        if path_lower.startswith("az://") or path_lower.startswith("azure://"):
            return StorageType.ADLS
        if "dfs.core.windows.net" in path_lower:
            return StorageType.ADLS
        return StorageType.LOCAL
