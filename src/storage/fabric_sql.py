"""Fabric SQL Endpoint storage backend."""
import struct
import threading
from typing import Optional

import polars as pl

from .base import StorageBase, TableInfo, AuthConfig


class FabricSQLStorage(StorageBase):
    """Microsoft Fabric SQL Endpoint storage backend."""

    def __init__(
        self,
        server: str,
        database: str,
        auth_config: Optional[AuthConfig] = None,
        credential=None,
        token=None,
    ):
        # base_path is constructed from server/database
        base_path = f"fabric://{server}/{database}"
        super().__init__(base_path, auth_config)
        self.server = server
        self.database = database
        self._connection = None
        self._credential = credential
        self._token = token
        self._lock = threading.Lock()  # Lock for thread-safe connection access

    def _get_connection(self):
        """Get or create a database connection."""
        if self._connection is not None:
            return self._connection

        import pyodbc

        # Use provided credential/token or create new one
        if self._token is not None:
            token = self._token
        elif self._credential is not None:
            token = self._credential.get_token("https://database.windows.net/.default")
        else:
            from azure.identity import InteractiveBrowserCredential
            credential = InteractiveBrowserCredential()
            token = credential.get_token("https://database.windows.net/.default")

        # Build connection string
        conn_str = (
            f"Driver={{ODBC Driver 17 for SQL Server}};"
            f"Server={self.server};"
            f"Database={self.database};"
            f"Encrypt=yes;"
            f"TrustServerCertificate=no;"
        )

        # Encode token in the format required by ODBC Driver 17
        token_bytes = token.token.encode("utf-16-le")
        token_struct = struct.pack(f"<I{len(token_bytes)}s", len(token_bytes), token_bytes)

        # Connect with token
        self._connection = pyodbc.connect(conn_str, attrs_before={
            1256: token_struct  # SQL_COPT_SS_ACCESS_TOKEN
        })

        return self._connection

    def execute_scalar(self, query: str):
        """Execute a query and return a single scalar value (thread-safe)."""
        with self._lock:
            conn = self._get_connection()
            cursor = conn.cursor()
            cursor.execute(query)
            result = cursor.fetchone()
            return result[0] if result else None

    def get_cursor(self):
        """Get a cursor for the connection (caller manages lock)."""
        conn = self._get_connection()
        return conn.cursor()

    def acquire_lock(self):
        """Acquire the connection lock."""
        self._lock.acquire()

    def release_lock(self):
        """Release the connection lock."""
        self._lock.release()

    def get_table_ref(self, table_path: str) -> str:
        """Convert table path to SQL table reference.

        Args:
            table_path: Path in format 'schema.table_name'

        Returns:
            SQL table reference like '[schema].[table_name]'

        Raises:
            ValueError: If path is not a valid SQL table reference
        """
        # Check if path is a file system path (not compatible with SQL)
        if "\\" in table_path or table_path.startswith("/") or ":" in table_path:
            raise ValueError(
                f"Invalid table path for Fabric SQL: '{table_path}'\n"
                f"Expected format: 'schema.table_name'\n"
                f"The metadata may have been generated from a different source type."
            )

        if "." in table_path:
            parts = table_path.split(".")
            return f"[{parts[0]}].[{parts[1]}]"
        else:
            return f"[{table_path}]"

    def list_tables(self, prefix: Optional[str] = None) -> list[TableInfo]:
        """List tables in the Fabric SQL database."""
        tables = []

        try:
            conn = self._get_connection()
            cursor = conn.cursor()

            # Query for tables with schema
            query = """
                SELECT TABLE_SCHEMA, TABLE_NAME
                FROM INFORMATION_SCHEMA.TABLES
                WHERE TABLE_TYPE = 'BASE TABLE'
                ORDER BY TABLE_SCHEMA, TABLE_NAME
            """
            cursor.execute(query)

            for row in cursor.fetchall():
                schema = row[0]
                name = row[1]
                full_name = f"{schema}.{name}"

                if prefix and not name.lower().startswith(prefix.lower()):
                    continue

                # Determine table type using shared detection logic
                table_type = self.detect_table_type(name)

                tables.append(TableInfo(
                    name=name,
                    path=full_name,  # Store as schema.table
                    table_type=table_type,
                ))

        except Exception as e:
            raise RuntimeError(f"Failed to list tables: {e}") from e

        return sorted(tables, key=lambda t: t.name)

    def read_delta(self, table_path: str, columns: Optional[list[str]] = None, limit: Optional[int] = None) -> pl.DataFrame:
        """Read a table from Fabric SQL into a Polars DataFrame."""
        conn = self._get_connection()

        # Check if path is a file system path (not compatible with SQL)
        if "\\" in table_path or table_path.startswith("/") or ":" in table_path:
            raise ValueError(
                f"Invalid table path for Fabric SQL: '{table_path}'\n"
                f"Expected format: 'schema.table_name'\n"
                f"The metadata may have been generated from a different source type."
            )

        # Path format is "schema.table_name" - use full reference
        if "." in table_path:
            parts = table_path.split(".")
            table_ref = f"[{parts[0]}].[{parts[1]}]"
        else:
            table_ref = f"[{table_path}]"

        # Build SELECT clause with optional TOP
        if limit:
            select_clause = f"SELECT TOP {limit}"
        else:
            select_clause = "SELECT"

        if columns:
            cols = ", ".join(f"[{c}]" for c in columns)
            query = f"{select_clause} {cols} FROM {table_ref}"
        else:
            query = f"{select_clause} * FROM {table_ref}"

        # Read into polars
        return pl.read_database(query, conn)

    def read_distinct_values(self, table_path: str, column_name: str) -> pl.DataFrame:
        """Read distinct values for a column from Fabric SQL."""
        conn = self._get_connection()

        # Path format is "schema.table_name" - use full reference
        if "." in table_path:
            parts = table_path.split(".")
            table_ref = f"[{parts[0]}].[{parts[1]}]"
        else:
            table_ref = f"[{table_path}]"

        query = f"SELECT DISTINCT [{column_name}] FROM {table_ref} WHERE [{column_name}] IS NOT NULL"

        return pl.read_database(query, conn)

    def get_row_count(self, table_path: str) -> int:
        """Get total row count for a table."""
        conn = self._get_connection()

        # Path format is "schema.table_name" - use full reference
        if "." in table_path:
            parts = table_path.split(".")
            table_ref = f"[{parts[0]}].[{parts[1]}]"
        else:
            table_ref = f"[{table_path}]"

        query = f"SELECT COUNT(*) AS cnt FROM {table_ref}"

        try:
            cursor = conn.cursor()
            cursor.execute(query)
            result = cursor.fetchone()
            return result[0] if result else 0
        except Exception:
            return 0

    def write_delta(
        self,
        df: pl.DataFrame,
        table_path: str,
        partition_by: Optional[list[str]] = None,
        mode: str = "overwrite",
    ) -> None:
        """Write not supported for Fabric SQL (read-only source)."""
        raise NotImplementedError("Writing to Fabric SQL is not supported. Use ADLS or local storage for output.")

    def exists(self, path: str) -> bool:
        """Check if a table exists."""
        try:
            conn = self._get_connection()
            cursor = conn.cursor()

            table_name = path.split(".")[-1] if "." in path else path

            cursor.execute(
                "SELECT 1 FROM INFORMATION_SCHEMA.TABLES WHERE TABLE_NAME = ?",
                (table_name,)
            )
            return cursor.fetchone() is not None

        except Exception:
            return False

    def get_schema(self, table_path: str) -> dict:
        """Get the schema of a table in Fabric SQL."""
        conn = self._get_connection()
        cursor = conn.cursor()

        table_name = table_path.split(".")[-1] if "." in table_path else table_path

        cursor.execute("""
            SELECT COLUMN_NAME, DATA_TYPE
            FROM INFORMATION_SCHEMA.COLUMNS
            WHERE TABLE_NAME = ?
            ORDER BY ORDINAL_POSITION
        """, (table_name,))

        return {row[0]: row[1] for row in cursor.fetchall()}

    def close(self):
        """Close the database connection."""
        if self._connection:
            self._connection.close()
            self._connection = None
