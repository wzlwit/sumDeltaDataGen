from typing import Optional

from src.storage.base import StorageBase, StorageType, AuthConfig, TableInfo
from src.storage.local import LocalStorage
from src.storage.adls import ADLSStorage
from src.storage.fabric_sql import FabricSQLStorage


class MetadataLoader:
    """Service for discovering and loading Delta table metadata."""

    def __init__(self, storage: StorageBase):
        self.storage = storage
        self._dim_tables: list[TableInfo] = []
        self._sum_tables: list[TableInfo] = []

    @classmethod
    def from_path(
        cls,
        path: str,
        auth_config: Optional[AuthConfig] = None,
        fabric_credential=None,
        fabric_token=None,
    ) -> "MetadataLoader":
        """Create MetadataLoader with auto-detected storage type.

        Args:
            path: Storage path (local, ADLS, or fabric://)
            auth_config: Optional authentication config for ADLS
            fabric_credential: Optional credential for Fabric SQL (reuse from connection)
            fabric_token: Optional token for Fabric SQL (reuse from connection)

        Returns:
            MetadataLoader instance with appropriate storage backend.
        """
        storage_type = StorageBase.detect_storage_type(path)

        if storage_type == StorageType.FABRIC_SQL:
            # Parse fabric://server/database format
            parts = path.replace("fabric://", "").split("/", 1)
            server = parts[0]
            database = parts[1] if len(parts) > 1 else ""
            storage = FabricSQLStorage(
                server, database, auth_config,
                credential=fabric_credential,
                token=fabric_token,
            )
        elif storage_type == StorageType.ADLS:
            storage = ADLSStorage(path, auth_config)
        else:
            storage = LocalStorage(path, auth_config)

        return cls(storage)

    def discover_tables(self) -> tuple[list[TableInfo], list[TableInfo]]:
        """Discover dim and sum tables in the storage location.

        Returns:
            Tuple of (dim_tables, sum_tables).
        """
        all_tables = self.storage.list_tables()

        self._dim_tables = [t for t in all_tables if t.table_type == "dim"]
        self._sum_tables = [t for t in all_tables if t.table_type == "sum"]

        return self._dim_tables, self._sum_tables

    def get_dim_tables(self) -> list[TableInfo]:
        """Get discovered dim tables."""
        if not self._dim_tables:
            self.discover_tables()
        return self._dim_tables

    def get_sum_tables(self) -> list[TableInfo]:
        """Get discovered sum tables."""
        if not self._sum_tables:
            self.discover_tables()
        return self._sum_tables

    def get_table_by_name(self, name: str) -> Optional[TableInfo]:
        """Find a table by name.

        Args:
            name: Table name to find

        Returns:
            TableInfo if found, None otherwise.
        """
        all_tables = self._dim_tables + self._sum_tables
        if not all_tables:
            self.discover_tables()
            all_tables = self._dim_tables + self._sum_tables

        for table in all_tables:
            if table.name == name:
                return table
        return None

    def refresh(self) -> tuple[list[TableInfo], list[TableInfo]]:
        """Re-scan storage and refresh table lists.

        Returns:
            Tuple of (dim_tables, sum_tables).
        """
        self._dim_tables = []
        self._sum_tables = []
        return self.discover_tables()
