import re
from typing import Optional

import polars as pl
from deltalake import DeltaTable, write_deltalake

from .base import StorageBase, TableInfo, AuthConfig, AuthMethod


class ADLSStorage(StorageBase):
    """Azure Data Lake Storage Gen2 backend."""

    def __init__(self, base_path: str, auth_config: Optional[AuthConfig] = None):
        super().__init__(base_path, auth_config)
        self._storage_options = self._build_storage_options()

    def _build_storage_options(self) -> dict:
        """Build storage options dict for delta-rs."""
        options = {}

        if not self.auth_config:
            return options

        if self.auth_config.account_name:
            options["account_name"] = self.auth_config.account_name

        if self.auth_config.method == AuthMethod.ACCOUNT_KEY:
            if self.auth_config.account_key:
                options["account_key"] = self.auth_config.account_key
        elif self.auth_config.method == AuthMethod.SAS_TOKEN:
            if self.auth_config.sas_token:
                options["sas_token"] = self.auth_config.sas_token
        elif self.auth_config.method == AuthMethod.DEFAULT_CREDENTIAL:
            options["use_azure_cli"] = "true"

        return options

    def _parse_adls_path(self, path: str) -> tuple[str, str, str]:
        """Parse ADLS path into account, container, and path components.

        Supports formats:
        - abfss://container@account.dfs.core.windows.net/path
        - abfs://container@account.dfs.core.windows.net/path
        """
        pattern = r"abfss?://([^@]+)@([^.]+)\.dfs\.core\.windows\.net/?(.*)"
        match = re.match(pattern, path)
        if match:
            container, account, blob_path = match.groups()
            return account, container, blob_path
        raise ValueError(f"Invalid ADLS path format: {path}")

    def _build_full_path(self, relative_path: str) -> str:
        """Build full ADLS path from relative path."""
        base = self.base_path.rstrip("/")
        if relative_path.startswith("abfss://") or relative_path.startswith("abfs://"):
            return relative_path
        return f"{base}/{relative_path}"

    def list_tables(self, prefix: Optional[str] = None) -> list[TableInfo]:
        """List Delta tables in ADLS container."""
        tables = []

        try:
            from azure.storage.filedatalake import DataLakeServiceClient
            from azure.identity import DefaultAzureCredential
        except ImportError as e:
            raise ImportError("azure-storage-file-datalake and azure-identity required for ADLS") from e

        account, container, base_blob_path = self._parse_adls_path(self.base_path)

        # Build service client based on auth method
        account_url = f"https://{account}.dfs.core.windows.net"

        if self.auth_config.method == AuthMethod.ACCOUNT_KEY:
            service_client = DataLakeServiceClient(
                account_url=account_url,
                credential=self.auth_config.account_key,
            )
        elif self.auth_config.method == AuthMethod.SAS_TOKEN:
            service_client = DataLakeServiceClient(
                account_url=account_url,
                credential=self.auth_config.sas_token,
            )
        else:
            service_client = DataLakeServiceClient(
                account_url=account_url,
                credential=DefaultAzureCredential(),
            )

        fs_client = service_client.get_file_system_client(container)

        # List directories at base path
        paths = fs_client.get_paths(path=base_blob_path, recursive=False)

        for path_info in paths:
            if not path_info.is_directory:
                continue

            name = path_info.name.split("/")[-1]
            if prefix and not name.startswith(prefix):
                continue

            # Check if it's a Delta table by looking for _delta_log
            delta_log_path = f"{path_info.name}/_delta_log"
            try:
                next(iter(fs_client.get_paths(path=delta_log_path, recursive=False, max_results=1)), None)
                is_delta = True
            except (StopIteration, Exception):
                is_delta = False

            if not is_delta:
                continue

            # Determine table type using shared detection logic
            table_type = self.detect_table_type(name)

            full_path = f"abfss://{container}@{account}.dfs.core.windows.net/{path_info.name}"
            tables.append(TableInfo(
                name=name,
                path=full_path,
                table_type=table_type,
            ))

        return sorted(tables, key=lambda t: t.name)

    def read_delta(self, table_path: str, columns: Optional[list[str]] = None, limit: Optional[int] = None) -> pl.DataFrame:
        """Read a Delta table from ADLS."""
        full_path = self._build_full_path(table_path)
        dt = DeltaTable(full_path, storage_options=self._storage_options)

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
        """Write a Polars DataFrame to ADLS Delta table."""
        full_path = self._build_full_path(table_path)

        write_deltalake(
            full_path,
            df.to_arrow(),
            partition_by=partition_by,
            mode=mode,
            storage_options=self._storage_options,
        )

    def exists(self, path: str) -> bool:
        """Check if a path exists in ADLS."""
        full_path = self._build_full_path(path)
        try:
            DeltaTable(full_path, storage_options=self._storage_options)
            return True
        except Exception:
            return False

    def get_schema(self, table_path: str) -> dict:
        """Get the schema of a Delta table in ADLS."""
        full_path = self._build_full_path(table_path)
        dt = DeltaTable(full_path, storage_options=self._storage_options)
        schema = dt.schema()

        return {field.name: str(field.type) for field in schema.fields}
