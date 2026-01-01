"""SurrealDB client wrapper for Surdantic."""

from __future__ import annotations

import asyncio
import logging
from contextlib import asynccontextmanager
from typing import Any, AsyncGenerator

from surrealdb import SurrealDB as Surreal

from surdantic.config import SurdanticConfig
from surdantic.exceptions import ConnectionError, QueryError

logger = logging.getLogger(__name__)


class SurrealClient:
    """Async SurrealDB client wrapper with connection management.

    Provides a high-level interface for interacting with SurrealDB,
    handling connection pooling, retries, and query execution.
    """

    def __init__(self, config: SurdanticConfig) -> None:
        self.config = config
        self._connection: Surreal | None = None
        self._connected = False
        self._lock = asyncio.Lock()

    async def connect(self) -> None:
        """Establish connection to SurrealDB."""
        async with self._lock:
            if self._connected:
                return

            try:
                self._connection = Surreal(self.config.surreal_url)
                await self._connection.connect()
                await self._connection.signin({
                    "user": self.config.surreal_user,
                    "pass": self.config.surreal_password,
                })
                await self._connection.use(
                    namespace=self.config.surreal_namespace,
                    database=self.config.surreal_database,
                )
                self._connected = True
                logger.info(
                    f"Connected to SurrealDB at {self.config.surreal_url} "
                    f"(ns: {self.config.surreal_namespace}, db: {self.config.surreal_database})"
                )
            except Exception as e:
                raise ConnectionError(f"Failed to connect to SurrealDB: {e}") from e

    async def disconnect(self) -> None:
        """Close the SurrealDB connection."""
        async with self._lock:
            if self._connection and self._connected:
                await self._connection.close()
                self._connected = False
                self._connection = None
                logger.info("Disconnected from SurrealDB")

    async def ensure_connected(self) -> Surreal:
        """Ensure connection is established and return the client."""
        if not self._connected or not self._connection:
            await self.connect()
        return self._connection  # type: ignore

    @asynccontextmanager
    async def session(self) -> AsyncGenerator[Surreal, None]:
        """Context manager for database operations."""
        client = await self.ensure_connected()
        try:
            yield client
        except Exception as e:
            logger.error(f"Database error: {e}")
            raise

    async def query(
        self,
        sql: str,
        params: dict[str, Any] | None = None,
    ) -> list[Any]:
        """Execute a raw SurrealQL query.

        Args:
            sql: The SurrealQL query string
            params: Optional query parameters

        Returns:
            Query results as a list
        """
        async with self.session() as client:
            try:
                result = await client.query(sql, params or {})
                # SurrealDB returns results wrapped in a list
                if isinstance(result, list):
                    # Extract the actual results from the response
                    all_results = []
                    for r in result:
                        if isinstance(r, dict) and "result" in r:
                            res = r["result"]
                            if isinstance(res, list):
                                all_results.extend(res)
                            else:
                                all_results.append(res)
                        elif isinstance(r, list):
                            all_results.extend(r)
                        else:
                            all_results.append(r)
                    return all_results
                return [result] if result else []
            except Exception as e:
                raise QueryError(f"Query failed: {e}", {"sql": sql}) from e

    async def create(
        self,
        table: str,
        data: dict[str, Any],
        record_id: str | None = None,
    ) -> dict[str, Any]:
        """Create a new record.

        Args:
            table: Table name
            data: Record data
            record_id: Optional specific record ID

        Returns:
            Created record
        """
        async with self.session() as client:
            try:
                thing = f"{table}:{record_id}" if record_id else table
                result = await client.create(thing, data)
                if isinstance(result, list) and len(result) > 0:
                    return result[0]
                return result
            except Exception as e:
                raise QueryError(f"Create failed: {e}") from e

    async def select(
        self,
        thing: str,
    ) -> list[dict[str, Any]] | dict[str, Any] | None:
        """Select records from a table or a specific record.

        Args:
            thing: Table name or record ID (table:id)

        Returns:
            Record(s) or None
        """
        async with self.session() as client:
            try:
                result = await client.select(thing)
                return result
            except Exception as e:
                raise QueryError(f"Select failed: {e}") from e

    async def update(
        self,
        thing: str,
        data: dict[str, Any],
    ) -> dict[str, Any] | None:
        """Update a record (full replace).

        Args:
            thing: Record ID (table:id)
            data: New record data

        Returns:
            Updated record
        """
        async with self.session() as client:
            try:
                result = await client.update(thing, data)
                if isinstance(result, list) and len(result) > 0:
                    return result[0]
                return result
            except Exception as e:
                raise QueryError(f"Update failed: {e}") from e

    async def merge(
        self,
        thing: str,
        data: dict[str, Any],
    ) -> dict[str, Any] | None:
        """Merge data into a record (partial update).

        Args:
            thing: Record ID (table:id)
            data: Data to merge

        Returns:
            Updated record
        """
        async with self.session() as client:
            try:
                result = await client.merge(thing, data)
                if isinstance(result, list) and len(result) > 0:
                    return result[0]
                return result
            except Exception as e:
                raise QueryError(f"Merge failed: {e}") from e

    async def delete(
        self,
        thing: str,
    ) -> dict[str, Any] | list[dict[str, Any]] | None:
        """Delete a record or all records in a table.

        Args:
            thing: Record ID (table:id) or table name

        Returns:
            Deleted record(s)
        """
        async with self.session() as client:
            try:
                result = await client.delete(thing)
                return result
            except Exception as e:
                raise QueryError(f"Delete failed: {e}") from e

    async def live(
        self,
        table: str,
        callback: Any = None,
    ) -> str:
        """Start a live query subscription.

        Args:
            table: Table to subscribe to
            callback: Optional callback for events

        Returns:
            Live query UUID
        """
        async with self.session() as client:
            try:
                result = await client.live(table, callback)
                return result
            except Exception as e:
                raise QueryError(f"Live query failed: {e}") from e

    async def kill(self, live_query_id: str) -> None:
        """Kill a live query subscription.

        Args:
            live_query_id: The UUID of the live query to kill
        """
        async with self.session() as client:
            try:
                await client.kill(live_query_id)
            except Exception as e:
                raise QueryError(f"Kill live query failed: {e}") from e
