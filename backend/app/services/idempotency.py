"""MySQL-backed idempotency store for confirmed inserts.

One row per (idempotency key, target table). The row keeps a hash of the values the
user confirmed and, once the insert succeeds, the exact response body. Because the
state lives in MySQL, dedupe survives restarts and is shared by every uvicorn
worker: an exact replay returns the stored response, the same key with different
values is a 409 and never inserts.
"""

from __future__ import annotations

import hashlib
import json
import logging
from typing import Any

from sqlalchemy.exc import DBAPIError

from ..db import DatabaseUnavailable, write_connection
from ..errors import ApiError

logger = logging.getLogger(__name__)

STORE_TABLE = "insert_idempotency"
TTL_SECONDS = 3600
IN_FLIGHT_TIMEOUT_SECONDS = 60


def canonical_payload(table: str, values: dict[str, Any] | None) -> str:
    """Stable text form of what was confirmed (sorted keys, stringified values)."""
    return json.dumps(
        {"table": table, "values": values or {}},
        sort_keys=True,
        separators=(",", ":"),
        default=str,
    )


def payload_hash(table: str, values: dict[str, Any] | None) -> str:
    """SHA-256 of the canonical payload: keys the stored response to its values."""
    return hashlib.sha256(canonical_payload(table, values).encode("utf-8")).hexdigest()


def _error_code(exc: DBAPIError) -> int | None:
    original = getattr(exc, "orig", None)
    args = getattr(original, "args", ()) or ()
    return args[0] if args and isinstance(args[0], int) else None


def _decode_response(raw: Any) -> dict:
    if isinstance(raw, (bytes, bytearray, memoryview)):
        raw = bytes(raw).decode("utf-8")
    if isinstance(raw, str):
        return json.loads(raw)
    return dict(raw)


class IdempotencyStore:
    """Claim / complete / release rows in `insert_idempotency`."""

    def claim(self, key: str, table: str, values: dict[str, Any] | None) -> dict | None:
        """Reserve the key, return a stored response on exact replay, or raise 409.

        Returns None when this caller is the first to use the key and should run
        the insert. Raises ApiError for a reused key with different values or a
        request that is still in flight.
        """
        digest = payload_hash(table, values)
        for _ in range(2):
            try:
                with write_connection() as connection:
                    connection.exec_driver_sql(
                        f"INSERT INTO `{STORE_TABLE}`"
                        " (idempotency_key, target_table, payload_hash, expires_at)"
                        " VALUES (%s, %s, %s, NOW() + INTERVAL %s SECOND)",
                        (key, table, digest, TTL_SECONDS),
                    )
                return None
            except DatabaseUnavailable:
                raise
            except DBAPIError as exc:
                if _error_code(exc) != 1062:
                    raise

            row = self._fetch(key, table)
            if row is None:
                continue  # the expired row was removed; try to claim again
            if row["payload_hash"] != digest:
                raise ApiError(
                    409,
                    "IDEMPOTENCY_CONFLICT",
                    "This idempotency key was already used with different values.",
                )
            if row["response"] is not None:
                return _decode_response(row["response"])
            if row["expired"] or row["stale"]:
                self._delete_claim(key, table, digest)
                continue
            raise ApiError(
                409,
                "IDEMPOTENCY_IN_PROGRESS",
                "A request with this idempotency key is already being processed.",
            )
        raise ApiError(
            409,
            "IDEMPOTENCY_IN_PROGRESS",
            "A request with this idempotency key is already being processed.",
        )

    def complete(
        self, key: str, table: str, values: dict[str, Any] | None, response: dict
    ) -> None:
        """Store the successful response so replays return the same body."""
        with write_connection() as connection:
            result = connection.exec_driver_sql(
                f"UPDATE `{STORE_TABLE}` SET response = %s"
                " WHERE idempotency_key = %s AND target_table = %s AND payload_hash = %s",
                (json.dumps(response, sort_keys=True), key, table, payload_hash(table, values)),
            )
            if result.rowcount != 1:
                logger.error(
                    "Idempotency row for key %r was replaced before its response was stored", key
                )

    def release(self, key: str, table: str, values: dict[str, Any] | None) -> None:
        """Drop an unfinished claim after a failed insert so a retry can proceed."""
        self._delete_claim(key, table, payload_hash(table, values))

    def _fetch(self, key: str, table: str):
        with write_connection() as connection:
            return (
                connection.exec_driver_sql(
                    "SELECT payload_hash, response,"
                    " expires_at <= NOW() AS expired,"
                    f" created_at <= NOW() - INTERVAL {int(IN_FLIGHT_TIMEOUT_SECONDS)} SECOND"
                    " AS stale"
                    f" FROM `{STORE_TABLE}`"
                    " WHERE idempotency_key = %s AND target_table = %s",
                    (key, table),
                )
                .mappings()
                .first()
            )

    def _delete_claim(self, key: str, table: str, digest: str) -> None:
        with write_connection() as connection:
            connection.exec_driver_sql(
                f"DELETE FROM `{STORE_TABLE}`"
                " WHERE idempotency_key = %s AND target_table = %s"
                " AND payload_hash = %s AND response IS NULL",
                (key, table, digest),
            )


idempotency_store = IdempotencyStore()
