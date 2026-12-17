"""Cryptographic and persistence foundation for Manager 2 server pairing.

This module deliberately does not open a listener, accept remote commands, or
deploy Core configurations. It creates signed, short-lived invitations and
stores only the derived one-time PSK plus a token hash for the future transport
handshake.
"""
from __future__ import annotations

import base64
import hashlib
from contextlib import contextmanager
from collections.abc import Iterator
import hmac
import ipaddress
import json
import os
import re
import secrets
import sqlite3
import stat
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import (
    Ed25519PrivateKey,
    Ed25519PublicKey,
)
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

INVITATION_FORMAT = "waterwall-manager2-invitation"
INVITATION_VERSION = 1
INVITATION_CODE_PREFIX = "WWM2."
DEFAULT_INVITATION_TTL_SECONDS = 300
MIN_INVITATION_TTL_SECONDS = 30
MAX_INVITATION_TTL_SECONDS = 600
INVITATION_ID_BYTES = 32
INVITATION_TOKEN_BYTES = 32
PAIRING_PSK_BYTES = 32
MAX_INVITATION_CODE_BYTES = 96 * 1024
MAX_INVITATION_JSON_BYTES = 64 * 1024

_DOMAIN_SEPARATOR = b"WaterWall Manager 2 invitation v1\x00"
_PSK_INFO = b"WaterWall Manager 2 one-time pairing PSK v1\x00"
_BASE_PATH_PATTERN = re.compile(r"^/[A-Za-z0-9_-]{32,100}$")
_WS_PATH_PATTERN = re.compile(
    r"^/[A-Za-z0-9_-]{32,100}/api/pairing/transport$"
)
_DNS_LABEL_PATTERN = re.compile(
    r"^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$"
)
_B64URL_PATTERN = re.compile(r"^[A-Za-z0-9_-]+$")


class PairingFoundationError(ValueError):
    """Safe error raised by the local pairing identity and invitation layer."""


@dataclass(frozen=True)
class PairingIdentity:
    """Stable local Manager identity; the private key never leaves this host."""

    manager_id: str
    public_key: str
    fingerprint: str


@dataclass(frozen=True)
class PairingCredentials:
    """Internal one-time Noise credential view; never serialize to a panel response."""

    manager_id: str
    remote_role: str
    psk: bytes = field(repr=False)
    expires_at: int


@dataclass(frozen=True)
class PairingInvitation:
    """A signed invitation code. The code is a temporary bearer secret."""

    code: str = field(repr=False)
    manager_id: str
    invitation_id: str
    remote_role: str
    endpoint: dict[str, Any]
    created_at: int
    expires_at: int
    fingerprint: str


@dataclass(frozen=True)
class DecodedPairingInvitation:
    """Validated public invitation metadata and an internal one-time PSK."""

    invitation: dict[str, Any]
    psk: bytes = field(repr=False)
    invitation_id_raw: bytes = field(repr=False)
    fingerprint: str


@dataclass(frozen=True)
class PairingPeer:
    """A verified remote Manager identity and the roles assigned on both endpoints."""

    manager_id: str
    public_key: str
    fingerprint: str
    local_role: str
    peer_role: str
    paired_at: int
    invitation_id: str


def _canonical_json(value: Any) -> bytes:
    try:
        return json.dumps(
            value,
            ensure_ascii=True,
            sort_keys=True,
            separators=(",", ":"),
            allow_nan=False,
        ).encode("utf-8")
    except (TypeError, ValueError, UnicodeError):
        raise PairingFoundationError("The pairing invitation cannot be encoded.") from None


def _reject_duplicate_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise PairingFoundationError("The pairing invitation contains duplicate fields.")
        result[key] = value
    return result


def _decode_json(raw: bytes) -> dict[str, Any]:
    if not raw or len(raw) > MAX_INVITATION_JSON_BYTES:
        raise PairingFoundationError("The pairing invitation is empty or too large.")
    try:
        value = json.loads(
            raw.decode("utf-8"),
            object_pairs_hook=_reject_duplicate_keys,
            parse_constant=lambda _value: (_ for _ in ()).throw(ValueError()),
        )
    except PairingFoundationError:
        raise
    except (UnicodeError, json.JSONDecodeError, ValueError, RecursionError):
        raise PairingFoundationError("The pairing invitation is not valid JSON.") from None
    if not isinstance(value, dict):
        raise PairingFoundationError("The pairing invitation has an invalid structure.")
    return value


def _encode_urlsafe(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def _decode_urlsafe(value: object, *, expected_bytes: int, field: str) -> bytes:
    if (
        not isinstance(value, str)
        or not value
        or len(value) > 256
        or not _B64URL_PATTERN.fullmatch(value)
    ):
        raise PairingFoundationError(f"The {field} is invalid.")
    try:
        raw = base64.b64decode(
            value.encode("ascii") + b"=" * (-len(value) % 4),
            altchars=b"-_",
            validate=True,
        )
    except (ValueError, UnicodeError):
        raise PairingFoundationError(f"The {field} is invalid.") from None
    canonical = _encode_urlsafe(raw)
    if len(raw) != expected_bytes or not hmac.compare_digest(canonical, value):
        raise PairingFoundationError(f"The {field} is invalid.")
    return raw


def _canonical_manager_id(value: object) -> str:
    if not isinstance(value, str):
        raise PairingFoundationError("The Manager identity is invalid.")
    try:
        canonical = str(uuid.UUID(value))
    except (ValueError, TypeError, AttributeError):
        raise PairingFoundationError("The Manager identity is invalid.") from None
    if canonical != value:
        raise PairingFoundationError("The Manager identity is not canonical.")
    return canonical


def _validate_role(value: object) -> str:
    if value not in {"client", "server"}:
        raise PairingFoundationError("Choose a supported remote endpoint role.")
    return str(value)


def _validate_host(value: object) -> str:
    if (
        not isinstance(value, str)
        or not value
        or value != value.strip()
        or len(value) > 253
        or any(character.isspace() for character in value)
        or any(character in value for character in "/\\@?#[]%")
    ):
        raise PairingFoundationError("The advertised server address is invalid.")
    try:
        address = ipaddress.ip_address(value)
    except ValueError:
        pass
    else:
        if address.is_unspecified or address.is_multicast:
            raise PairingFoundationError("A wildcard or multicast address cannot be advertised.")
        return address.compressed

    try:
        normalized = value.rstrip(".").encode("idna").decode("ascii").lower()
    except UnicodeError:
        raise PairingFoundationError("The advertised server address is invalid.") from None
    if (
        not normalized
        or len(normalized) > 253
        or any(not _DNS_LABEL_PATTERN.fullmatch(label) for label in normalized.split("."))
    ):
        raise PairingFoundationError("The advertised server address is invalid.")
    return normalized


def _validate_endpoint(value: object) -> dict[str, Any]:
    if not isinstance(value, dict) or set(value) != {"scheme", "host", "port", "path"}:
        raise PairingFoundationError("The pairing endpoint is incomplete.")
    if value.get("scheme") != "ws":
        raise PairingFoundationError("The pairing endpoint must use the direct HTTP WebSocket transport.")
    host = _validate_host(value.get("host"))
    port = value.get("port")
    if isinstance(port, bool) or not isinstance(port, int) or not 1024 <= port <= 65535:
        raise PairingFoundationError("The panel port in the pairing endpoint is invalid.")
    path = value.get("path")
    if not isinstance(path, str) or not _WS_PATH_PATTERN.fullmatch(path):
        raise PairingFoundationError("The panel pairing path is invalid.")
    return {"scheme": "ws", "host": host, "port": port, "path": path}


def _validate_time_window(created_at: object, expires_at: object, now_epoch: int) -> tuple[int, int]:
    if (
        isinstance(created_at, bool)
        or not isinstance(created_at, int)
        or isinstance(expires_at, bool)
        or not isinstance(expires_at, int)
    ):
        raise PairingFoundationError("The pairing invitation time window is invalid.")
    if created_at < 0 or expires_at <= created_at:
        raise PairingFoundationError("The pairing invitation time window is invalid.")
    ttl = expires_at - created_at
    if not MIN_INVITATION_TTL_SECONDS <= ttl <= MAX_INVITATION_TTL_SECONDS:
        raise PairingFoundationError("The pairing invitation lifetime is outside the allowed range.")
    if created_at > now_epoch + 30:
        raise PairingFoundationError("The pairing invitation was created in the future.")
    if expires_at <= now_epoch:
        raise PairingFoundationError("The pairing invitation has expired.")
    return created_at, expires_at


def _ensure_private_directory(path: Path) -> None:
    try:
        path.mkdir(mode=0o700, parents=False, exist_ok=True)
        info = os.lstat(path)
    except OSError:
        raise PairingFoundationError("The private pairing directory is unavailable.") from None
    if (
        not stat.S_ISDIR(info.st_mode)
        or info.st_uid != os.geteuid()
        or info.st_mode & 0o077
        or not info.st_mode & stat.S_IRUSR
        or not info.st_mode & stat.S_IWUSR
        or not info.st_mode & stat.S_IXUSR
    ):
        raise PairingFoundationError("The private pairing directory has unsafe ownership or permissions.")


def _ensure_state_directory(state_directory: str | os.PathLike[str]) -> Path:
    path = Path(state_directory)
    try:
        info = os.lstat(path)
    except OSError:
        raise PairingFoundationError("The Manager private state directory is unavailable.") from None
    if (
        not stat.S_ISDIR(info.st_mode)
        or info.st_uid != os.geteuid()
        or info.st_mode & 0o077
        or not info.st_mode & stat.S_IWUSR
        or not info.st_mode & stat.S_IXUSR
    ):
        raise PairingFoundationError("The Manager private state directory has unsafe ownership or permissions.")
    return path


def _write_new_private_file(path: Path, content: bytes) -> None:
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0)
    try:
        descriptor = os.open(path, flags, 0o600)
    except FileExistsError:
        return
    except OSError:
        raise PairingFoundationError("The private pairing file could not be created.") from None
    try:
        os.fchmod(descriptor, 0o600)
        view = memoryview(content)
        while view:
            written = os.write(descriptor, view)
            if written <= 0:
                raise OSError("short write")
            view = view[written:]
        os.fsync(descriptor)
    except OSError:
        try:
            os.unlink(path)
        except OSError:
            pass
        raise PairingFoundationError("The private pairing file could not be written.") from None
    finally:
        os.close(descriptor)


def _read_private_file(path: Path, *, max_bytes: int) -> bytes:
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)
    try:
        descriptor = os.open(path, flags)
    except OSError:
        raise PairingFoundationError("The private pairing file is unavailable.") from None
    try:
        info = os.fstat(descriptor)
        if (
            not stat.S_ISREG(info.st_mode)
            or info.st_uid != os.geteuid()
            or info.st_mode & 0o077
            or info.st_nlink != 1
            or info.st_size < 1
            or info.st_size > max_bytes
        ):
            raise PairingFoundationError("The private pairing file has unsafe ownership or permissions.")
        chunks: list[bytes] = []
        remaining = max_bytes + 1
        while remaining:
            block = os.read(descriptor, min(65_536, remaining))
            if not block:
                break
            chunks.append(block)
            remaining -= len(block)
        content = b"".join(chunks)
        if len(content) > max_bytes:
            raise PairingFoundationError("The private pairing file is too large.")
        return content
    finally:
        os.close(descriptor)


def _ensure_identity(state_directory: str | os.PathLike[str]) -> tuple[PairingIdentity, Ed25519PrivateKey, Path]:
    state_path = _ensure_state_directory(state_directory)
    pairing_directory = state_path / "pairing"
    _ensure_private_directory(pairing_directory)

    manager_id_path = pairing_directory / "manager-id"
    key_path = pairing_directory / "manager-identity.pem"

    if not os.path.lexists(manager_id_path):
        _write_new_private_file(manager_id_path, (str(uuid.uuid4()) + "\n").encode("ascii"))
    manager_id_raw = _read_private_file(manager_id_path, max_bytes=128)
    try:
        manager_id_text = manager_id_raw.decode("ascii").strip()
        manager_id = _canonical_manager_id(manager_id_text)
    except (UnicodeError, PairingFoundationError):
        raise PairingFoundationError("The stored Manager identity is invalid.") from None

    if not os.path.lexists(key_path):
        private_key = Ed25519PrivateKey.generate()
        private_pem = private_key.private_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PrivateFormat.PKCS8,
            encryption_algorithm=serialization.NoEncryption(),
        )
        _write_new_private_file(key_path, private_pem)

    key_pem = _read_private_file(key_path, max_bytes=16_384)
    try:
        loaded = serialization.load_pem_private_key(key_pem, password=None)
    except (ValueError, TypeError):
        raise PairingFoundationError("The stored Manager signing key is invalid.") from None
    if not isinstance(loaded, Ed25519PrivateKey):
        raise PairingFoundationError("The stored Manager signing key is not Ed25519.")

    public_raw = loaded.public_key().public_bytes(
        encoding=serialization.Encoding.Raw,
        format=serialization.PublicFormat.Raw,
    )
    public_text = _encode_urlsafe(public_raw)
    fingerprint = "sha256:" + hashlib.sha256(public_raw).hexdigest()
    return PairingIdentity(manager_id, public_text, fingerprint), loaded, pairing_directory


def _derive_pairing_psk(token: bytes, invitation_id: bytes, manager_id: str) -> bytes:
    if len(token) != INVITATION_TOKEN_BYTES or len(invitation_id) != INVITATION_ID_BYTES:
        raise PairingFoundationError("The pairing credential material is invalid.")
    manager_uuid = uuid.UUID(_canonical_manager_id(manager_id))
    return HKDF(
        algorithm=hashes.SHA256(),
        length=PAIRING_PSK_BYTES,
        salt=invitation_id,
        info=_PSK_INFO + manager_uuid.bytes,
    ).derive(token)


def _ensure_registry_file(path: Path) -> None:
    flags = os.O_RDWR | getattr(os, "O_NOFOLLOW", 0)
    try:
        descriptor = os.open(path, flags | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:
        try:
            descriptor = os.open(path, flags)
        except OSError:
            raise PairingFoundationError("The pairing registry is unavailable.") from None
    except OSError:
        raise PairingFoundationError("The pairing registry is unavailable.") from None
    try:
        info = os.fstat(descriptor)
        if (
            not stat.S_ISREG(info.st_mode)
            or info.st_uid != os.geteuid()
            or info.st_mode & 0o077
            or info.st_nlink != 1
        ):
            raise PairingFoundationError("The pairing registry has unsafe ownership or permissions.")
        os.fchmod(descriptor, 0o600)
    finally:
        os.close(descriptor)


class PairingRegistry:
    """Owner-only SQLite store for short-lived invitation credentials."""

    def __init__(self, state_directory: str | os.PathLike[str]) -> None:
        _identity, _private_key, directory = _ensure_identity(state_directory)
        self.path = directory / "invitations.sqlite3"
        _ensure_registry_file(self.path)
        try:
            with self._connect() as connection:
                connection.execute(
                    """
                    CREATE TABLE IF NOT EXISTS pairing_invitations (
                        invitation_id TEXT PRIMARY KEY,
                        token_sha256 TEXT NOT NULL,
                        manager_id TEXT NOT NULL,
                        remote_role TEXT NOT NULL CHECK (remote_role IN ('client', 'server')),
                        psk BLOB NOT NULL,
                        created_at INTEGER NOT NULL,
                        expires_at INTEGER NOT NULL,
                        consumed_at INTEGER
                    )
                    """
                )
                connection.execute(
                    "CREATE INDEX IF NOT EXISTS pairing_invitations_expiry "
                    "ON pairing_invitations(expires_at)"
                )
                connection.execute(
                    """
                    CREATE TABLE IF NOT EXISTS pairing_peers (
                        manager_id TEXT PRIMARY KEY,
                        public_key TEXT NOT NULL,
                        fingerprint TEXT NOT NULL UNIQUE,
                        local_role TEXT NOT NULL CHECK (local_role IN ('client', 'server')),
                        peer_role TEXT NOT NULL CHECK (peer_role IN ('client', 'server')),
                        paired_at INTEGER NOT NULL,
                        invitation_id TEXT NOT NULL
                    )
                    """
                )
                connection.execute(
                    "CREATE INDEX IF NOT EXISTS pairing_peers_paired_at "
                    "ON pairing_peers(paired_at)"
                )
        except sqlite3.Error:
            raise PairingFoundationError("The pairing registry could not be initialized.") from None

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        connection = sqlite3.connect(
            self.path,
            timeout=5.0,
            isolation_level=None,
        )
        try:
            connection.row_factory = sqlite3.Row
            connection.execute("PRAGMA busy_timeout = 5000")
            connection.execute("PRAGMA foreign_keys = ON")
            connection.execute("PRAGMA trusted_schema = OFF")
            connection.execute("PRAGMA journal_mode = DELETE")
            yield connection
        finally:
            connection.close()

    def issue(
        self,
        *,
        invitation_id: str,
        token: bytes,
        manager_id: str,
        remote_role: str,
        psk: bytes,
        created_at: int,
        expires_at: int,
    ) -> None:
        if len(token) != INVITATION_TOKEN_BYTES or len(psk) != PAIRING_PSK_BYTES:
            raise PairingFoundationError("The pairing credential material is invalid.")
        token_hash = hashlib.sha256(token).hexdigest()
        try:
            with self._connect() as connection:
                connection.execute(
                    """
                    INSERT INTO pairing_invitations (
                        invitation_id, token_sha256, manager_id, remote_role,
                        psk, created_at, expires_at, consumed_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, NULL)
                    """,
                    (
                        invitation_id,
                        token_hash,
                        manager_id,
                        remote_role,
                        sqlite3.Binary(psk),
                        created_at,
                        expires_at,
                    ),
                )
        except sqlite3.IntegrityError:
            raise PairingFoundationError("The pairing invitation could not be registered.") from None
        except sqlite3.Error:
            raise PairingFoundationError("The pairing registry could not be updated.") from None

    def get_pending_credentials(
        self,
        invitation_id: str,
        *,
        now_epoch: int | None = None,
    ) -> PairingCredentials:
        now = int(time.time()) if now_epoch is None else now_epoch
        try:
            with self._connect() as connection:
                row = connection.execute(
                    """
                    SELECT manager_id, remote_role, psk, expires_at, consumed_at
                    FROM pairing_invitations
                    WHERE invitation_id = ?
                    """,
                    (invitation_id,),
                ).fetchone()
        except sqlite3.Error:
            raise PairingFoundationError("The pairing registry could not be read.") from None
        if row is None or row["consumed_at"] is not None or int(row["expires_at"]) <= now:
            raise PairingFoundationError("The pairing invitation is unavailable or has expired.")
        psk = bytes(row["psk"])
        if len(psk) != PAIRING_PSK_BYTES:
            raise PairingFoundationError("The stored pairing credential is invalid.")
        return PairingCredentials(
            manager_id=str(row["manager_id"]),
            remote_role=str(row["remote_role"]),
            psk=psk,
            expires_at=int(row["expires_at"]),
        )

    def consume(
        self,
        invitation_id: str,
        *,
        now_epoch: int | None = None,
    ) -> PairingCredentials:
        now = int(time.time()) if now_epoch is None else now_epoch
        try:
            with self._connect() as connection:
                connection.execute("BEGIN IMMEDIATE")
                row = connection.execute(
                    """
                    SELECT manager_id, remote_role, psk, expires_at, consumed_at
                    FROM pairing_invitations
                    WHERE invitation_id = ?
                    """,
                    (invitation_id,),
                ).fetchone()
                if row is None or row["consumed_at"] is not None or int(row["expires_at"]) <= now:
                    connection.rollback()
                    raise PairingFoundationError("The pairing invitation is unavailable or has expired.")
                psk = bytes(row["psk"])
                if len(psk) != PAIRING_PSK_BYTES:
                    connection.rollback()
                    raise PairingFoundationError("The stored pairing credential is invalid.")
                updated = connection.execute(
                    """
                    UPDATE pairing_invitations
                    SET consumed_at = ?
                    WHERE invitation_id = ? AND consumed_at IS NULL
                    """,
                    (now, invitation_id),
                )
                if updated.rowcount != 1:
                    connection.rollback()
                    raise PairingFoundationError("The pairing invitation has already been used.")
                connection.commit()
        except PairingFoundationError:
            raise
        except sqlite3.Error:
            raise PairingFoundationError("The pairing registry could not consume the invitation.") from None
        return PairingCredentials(
            manager_id=str(row["manager_id"]),
            remote_role=str(row["remote_role"]),
            psk=psk,
            expires_at=int(row["expires_at"]),
        )

    def _store_peer(
        self,
        connection: sqlite3.Connection,
        *,
        manager_id: str,
        public_key: str,
        fingerprint: str,
        local_role: str,
        peer_role: str,
        paired_at: int,
        invitation_id: str,
    ) -> PairingPeer:
        existing = connection.execute(
            """
            SELECT manager_id, public_key, fingerprint, local_role, peer_role
            FROM pairing_peers
            WHERE manager_id = ? OR fingerprint = ?
            """,
            (manager_id, fingerprint),
        ).fetchone()
        if existing is not None:
            if (
                str(existing["manager_id"]) != manager_id
                or str(existing["public_key"]) != public_key
                or str(existing["fingerprint"]) != fingerprint
                or str(existing["local_role"]) != local_role
                or str(existing["peer_role"]) != peer_role
            ):
                raise PairingFoundationError(
                    "This Manager identity conflicts with an existing paired identity."
                )
            connection.execute(
                """
                UPDATE pairing_peers
                SET paired_at = ?, invitation_id = ?
                WHERE manager_id = ?
                """,
                (paired_at, invitation_id, manager_id),
            )
        else:
            connection.execute(
                """
                INSERT INTO pairing_peers (
                    manager_id, public_key, fingerprint, local_role, peer_role,
                    paired_at, invitation_id
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    manager_id,
                    public_key,
                    fingerprint,
                    local_role,
                    peer_role,
                    paired_at,
                    invitation_id,
                ),
            )
        return PairingPeer(
            manager_id=manager_id,
            public_key=public_key,
            fingerprint=fingerprint,
            local_role=local_role,
            peer_role=peer_role,
            paired_at=paired_at,
            invitation_id=invitation_id,
        )

    def register_peer(
        self,
        *,
        manager_id: str,
        public_key: str,
        fingerprint: str,
        local_role: str,
        peer_role: str,
        paired_at: int,
        invitation_id: str,
    ) -> PairingPeer:
        try:
            with self._connect() as connection:
                connection.execute("BEGIN IMMEDIATE")
                peer = self._store_peer(
                    connection,
                    manager_id=manager_id,
                    public_key=public_key,
                    fingerprint=fingerprint,
                    local_role=local_role,
                    peer_role=peer_role,
                    paired_at=paired_at,
                    invitation_id=invitation_id,
                )
                connection.commit()
                return peer
        except PairingFoundationError:
            raise
        except sqlite3.IntegrityError:
            raise PairingFoundationError("The paired Manager identity could not be registered.") from None
        except sqlite3.Error:
            raise PairingFoundationError("The paired Manager registry could not be updated.") from None

    def complete_invitation_and_register_peer(
        self,
        invitation_id: str,
        *,
        inviter_manager_id: str,
        peer_manager_id: str,
        public_key: str,
        fingerprint: str,
        local_role: str,
        peer_role: str,
        paired_at: int,
        now_epoch: int | None = None,
    ) -> PairingCredentials:
        now = int(time.time()) if now_epoch is None else now_epoch
        try:
            with self._connect() as connection:
                connection.execute("BEGIN IMMEDIATE")
                row = connection.execute(
                    """
                    SELECT manager_id, remote_role, psk, expires_at, consumed_at
                    FROM pairing_invitations
                    WHERE invitation_id = ?
                    """,
                    (invitation_id,),
                ).fetchone()
                if (
                    row is None
                    or row["consumed_at"] is not None
                    or int(row["expires_at"]) <= now
                ):
                    connection.rollback()
                    raise PairingFoundationError(
                        "The pairing invitation is unavailable or has expired."
                    )
                if (
                    str(row["manager_id"]) != inviter_manager_id
                    or str(row["remote_role"]) != peer_role
                    or local_role != ("server" if peer_role == "client" else "client")
                ):
                    connection.rollback()
                    raise PairingFoundationError(
                        "The pairing request does not match the invited endpoint role."
                    )
                psk = bytes(row["psk"])
                if len(psk) != PAIRING_PSK_BYTES:
                    connection.rollback()
                    raise PairingFoundationError("The stored pairing credential is invalid.")
                peer = self._store_peer(
                    connection,
                    manager_id=peer_manager_id,
                    public_key=public_key,
                    fingerprint=fingerprint,
                    local_role=local_role,
                    peer_role=peer_role,
                    paired_at=paired_at,
                    invitation_id=invitation_id,
                )
                updated = connection.execute(
                    """
                    UPDATE pairing_invitations
                    SET consumed_at = ?
                    WHERE invitation_id = ? AND consumed_at IS NULL
                    """,
                    (now, invitation_id),
                )
                if updated.rowcount != 1:
                    connection.rollback()
                    raise PairingFoundationError(
                        "The pairing invitation has already been used."
                    )
                connection.commit()
        except PairingFoundationError:
            raise
        except sqlite3.IntegrityError:
            raise PairingFoundationError(
                "The paired Manager identity could not be registered."
            ) from None
        except sqlite3.Error:
            raise PairingFoundationError(
                "The pairing registry could not complete the invitation."
            ) from None
        return PairingCredentials(
            manager_id=str(row["manager_id"]),
            remote_role=str(row["remote_role"]),
            psk=psk,
            expires_at=int(row["expires_at"]),
        )

    def forget_peer(self, manager_id: str) -> bool:
        """Remove one peer from this local registry without changing the remote Manager."""
        canonical_id = _canonical_manager_id(manager_id)
        try:
            with self._connect() as connection:
                connection.execute("BEGIN IMMEDIATE")
                result = connection.execute(
                    "DELETE FROM pairing_peers WHERE manager_id = ?",
                    (canonical_id,),
                )
                connection.commit()
                return result.rowcount == 1
        except sqlite3.Error:
            raise PairingFoundationError("The paired Manager registry could not be updated.") from None

    def list_peers(self) -> list[PairingPeer]:
        try:
            with self._connect() as connection:
                rows = connection.execute(
                    """
                    SELECT manager_id, public_key, fingerprint, local_role, peer_role,
                           paired_at, invitation_id
                    FROM pairing_peers
                    ORDER BY paired_at DESC, manager_id
                    """
                ).fetchall()
        except sqlite3.Error:
            raise PairingFoundationError("The paired Manager registry could not be read.") from None
        return [
            PairingPeer(
                manager_id=str(row["manager_id"]),
                public_key=str(row["public_key"]),
                fingerprint=str(row["fingerprint"]),
                local_role=str(row["local_role"]),
                peer_role=str(row["peer_role"]),
                paired_at=int(row["paired_at"]),
                invitation_id=str(row["invitation_id"]),
            )
            for row in rows
        ]


def get_pairing_identity(
    state_directory: str | os.PathLike[str],
) -> PairingIdentity:
    """Return local public identity metadata without exposing the private key."""
    identity, _private_key, _directory = _ensure_identity(state_directory)
    return identity


def get_pairing_peers(
    state_directory: str | os.PathLike[str],
) -> list[PairingPeer]:
    return PairingRegistry(state_directory).list_peers()


def register_pairing_peer(
    state_directory: str | os.PathLike[str],
    *,
    manager_id: str,
    public_key: str,
    fingerprint: str,
    local_role: str,
    peer_role: str,
    invitation_id: str,
    paired_at: int | None = None,
) -> PairingPeer:
    manager_id = _canonical_manager_id(manager_id)
    public_raw = _decode_urlsafe(
        public_key, expected_bytes=32, field="paired Manager public key"
    )
    expected_fingerprint = "sha256:" + hashlib.sha256(public_raw).hexdigest()
    if not isinstance(fingerprint, str) or not hmac.compare_digest(
        expected_fingerprint, fingerprint
    ):
        raise PairingFoundationError("The paired Manager fingerprint is invalid.")
    local_role = _validate_role(local_role)
    peer_role = _validate_role(peer_role)
    if local_role == peer_role:
        raise PairingFoundationError("Paired endpoint roles must be complementary.")
    raw_invitation_id = _decode_urlsafe(
        invitation_id, expected_bytes=INVITATION_ID_BYTES, field="invitation identifier"
    )
    if paired_at is None:
        paired_at = int(time.time())
    if isinstance(paired_at, bool) or not isinstance(paired_at, int) or paired_at < 0:
        raise PairingFoundationError("The paired Manager timestamp is invalid.")
    return PairingRegistry(state_directory).register_peer(
        manager_id=manager_id,
        public_key=_encode_urlsafe(public_raw),
        fingerprint=fingerprint,
        local_role=local_role,
        peer_role=peer_role,
        paired_at=paired_at,
        invitation_id=_encode_urlsafe(raw_invitation_id),
    )


def forget_pairing_peer(
    state_directory: str | os.PathLike[str],
    manager_id: str,
) -> bool:
    """Forget one remote identity from this installation only."""
    canonical_id = _canonical_manager_id(manager_id)
    return PairingRegistry(state_directory).forget_peer(canonical_id)


def create_pairing_invitation(
    state_directory: str | os.PathLike[str],
    *,
    advertised_host: str,
    panel_port: int,
    panel_base_path: str,
    remote_role: str,
    ttl_seconds: int = DEFAULT_INVITATION_TTL_SECONDS,
    now_epoch: int | None = None,
) -> PairingInvitation:
    """Create one signed WWM2 code for a future encrypted panel-to-panel exchange."""
    now = int(time.time()) if now_epoch is None else now_epoch
    if isinstance(now, bool) or not isinstance(now, int) or now < 0:
        raise PairingFoundationError("The pairing clock value is invalid.")
    if (
        isinstance(ttl_seconds, bool)
        or not isinstance(ttl_seconds, int)
        or not MIN_INVITATION_TTL_SECONDS <= ttl_seconds <= MAX_INVITATION_TTL_SECONDS
    ):
        raise PairingFoundationError("Choose an invitation lifetime between 30 and 600 seconds.")
    if isinstance(panel_port, bool) or not isinstance(panel_port, int) or not 1024 <= panel_port <= 65535:
        raise PairingFoundationError("The Manager panel port is invalid.")
    host = _validate_host(advertised_host)
    if not isinstance(panel_base_path, str) or not _BASE_PATH_PATTERN.fullmatch(panel_base_path):
        raise PairingFoundationError("The Manager private panel path is invalid.")
    role = _validate_role(remote_role)

    identity, private_key, _directory = _ensure_identity(state_directory)
    invitation_id_raw = secrets.token_bytes(INVITATION_ID_BYTES)
    token = secrets.token_bytes(INVITATION_TOKEN_BYTES)
    created_at = now
    expires_at = now + ttl_seconds
    psk = _derive_pairing_psk(token, invitation_id_raw, identity.manager_id)
    invitation_id = _encode_urlsafe(invitation_id_raw)
    endpoint = {
        "scheme": "ws",
        "host": host,
        "port": panel_port,
        "path": f"{panel_base_path}/api/pairing/transport",
    }

    invitation_payload = {
        "format": INVITATION_FORMAT,
        "version": INVITATION_VERSION,
        "manager_id": identity.manager_id,
        "invitation_id": invitation_id,
        "token": _encode_urlsafe(token),
        "created_at": created_at,
        "expires_at": expires_at,
        "endpoint": endpoint,
        "remote_role": role,
        "manager_public_key": identity.public_key,
        "manager_fingerprint": identity.fingerprint,
    }
    signature = _encode_urlsafe(
        private_key.sign(_DOMAIN_SEPARATOR + _canonical_json(invitation_payload))
    )
    document = {"invitation": invitation_payload, "signature": signature}
    encoded_document = _canonical_json(document)
    if len(encoded_document) > MAX_INVITATION_JSON_BYTES:
        raise PairingFoundationError("The pairing invitation is too large to encode.")
    code = INVITATION_CODE_PREFIX + _encode_urlsafe(encoded_document)
    if len(code.encode("ascii")) > MAX_INVITATION_CODE_BYTES:
        raise PairingFoundationError("The pairing invitation code is too large.")

    PairingRegistry(state_directory).issue(
        invitation_id=invitation_id,
        token=token,
        manager_id=identity.manager_id,
        remote_role=role,
        psk=psk,
        created_at=created_at,
        expires_at=expires_at,
    )
    return PairingInvitation(
        code=code,
        manager_id=identity.manager_id,
        invitation_id=invitation_id,
        remote_role=role,
        endpoint=endpoint,
        created_at=created_at,
        expires_at=expires_at,
        fingerprint=identity.fingerprint,
    )


def decode_pairing_invitation_code(
    code: object,
    *,
    now_epoch: int | None = None,
) -> dict[str, Any]:
    """Authenticate an invitation before network use; omit the bearer token from returned metadata."""
    now = int(time.time()) if now_epoch is None else now_epoch
    if isinstance(now, bool) or not isinstance(now, int) or now < 0:
        raise PairingFoundationError("The pairing clock value is invalid.")
    if (
        not isinstance(code, str)
        or not code.startswith(INVITATION_CODE_PREFIX)
        or len(code) > MAX_INVITATION_CODE_BYTES
    ):
        raise PairingFoundationError("Enter a valid Manager 2 connection code.")
    encoded = code[len(INVITATION_CODE_PREFIX):]
    if not encoded or not _B64URL_PATTERN.fullmatch(encoded):
        raise PairingFoundationError("The connection code contains invalid characters.")
    try:
        raw = base64.b64decode(
            encoded.encode("ascii") + b"=" * (-len(encoded) % 4),
            altchars=b"-_",
            validate=True,
        )
    except (ValueError, UnicodeError):
        raise PairingFoundationError("The connection code contains invalid characters.") from None
    if not raw or _encode_urlsafe(raw) != encoded or len(raw) > MAX_INVITATION_JSON_BYTES:
        raise PairingFoundationError("The connection code is invalid or too large.")
    document = _decode_json(raw)
    if set(document) != {"invitation", "signature"}:
        raise PairingFoundationError("The connection code has an unsupported structure.")
    invitation = document.get("invitation")
    if not isinstance(invitation, dict):
        raise PairingFoundationError("The connection code has an invalid invitation.")
    expected_fields = {
        "format",
        "version",
        "manager_id",
        "invitation_id",
        "token",
        "created_at",
        "expires_at",
        "endpoint",
        "remote_role",
        "manager_public_key",
        "manager_fingerprint",
    }
    if set(invitation) != expected_fields:
        raise PairingFoundationError("The connection code has an unsupported invitation format.")
    if invitation.get("format") != INVITATION_FORMAT or type(invitation.get("version")) is not int or invitation.get("version") != INVITATION_VERSION:
        raise PairingFoundationError("The connection code version is unsupported.")
    manager_id = _canonical_manager_id(invitation.get("manager_id"))
    invitation_id_raw = _decode_urlsafe(
        invitation.get("invitation_id"),
        expected_bytes=INVITATION_ID_BYTES,
        field="invitation identifier",
    )
    token = _decode_urlsafe(
        invitation.get("token"),
        expected_bytes=INVITATION_TOKEN_BYTES,
        field="invitation token",
    )
    created_at, expires_at = _validate_time_window(
        invitation.get("created_at"),
        invitation.get("expires_at"),
        now,
    )
    endpoint = _validate_endpoint(invitation.get("endpoint"))
    remote_role = _validate_role(invitation.get("remote_role"))

    public_raw = _decode_urlsafe(
        invitation.get("manager_public_key"),
        expected_bytes=32,
        field="Manager public key",
    )
    fingerprint = "sha256:" + hashlib.sha256(public_raw).hexdigest()
    supplied_fingerprint = invitation.get("manager_fingerprint")
    if not isinstance(supplied_fingerprint, str) or not hmac.compare_digest(fingerprint, supplied_fingerprint):
        raise PairingFoundationError("The Manager identity fingerprint is invalid.")
    signature = _decode_urlsafe(document.get("signature"), expected_bytes=64, field="invitation signature")
    try:
        Ed25519PublicKey.from_public_bytes(public_raw).verify(
            signature,
            _DOMAIN_SEPARATOR + _canonical_json(invitation),
        )
    except (InvalidSignature, ValueError):
        raise PairingFoundationError("The connection code signature is invalid or has been modified.") from None

    # Derive the PSK locally for the eventual Noise exchange. Do not expose it
    # through the panel API or add it to logs/diagnostics.
    psk = _derive_pairing_psk(token, invitation_id_raw, manager_id)
    public_invitation = {
        key: value for key, value in invitation.items() if key != "token"
    }
    public_invitation.update(
        {
            "endpoint": endpoint,
            "remote_role": remote_role,
            "created_at": created_at,
            "expires_at": expires_at,
        }
    )
    return DecodedPairingInvitation(
        invitation=public_invitation,
        psk=psk,
        invitation_id_raw=invitation_id_raw,
        fingerprint=fingerprint,
    )


def load_pending_pairing_credentials(
    state_directory: str | os.PathLike[str],
    invitation_id: str,
    *,
    now_epoch: int | None = None,
) -> PairingCredentials:
    """Load credentials for a pending invitation; meant only for the future Noise handler."""
    raw_id = _decode_urlsafe(
        invitation_id,
        expected_bytes=INVITATION_ID_BYTES,
        field="invitation identifier",
    )
    return PairingRegistry(state_directory).get_pending_credentials(
        _encode_urlsafe(raw_id),
        now_epoch=now_epoch,
    )


def consume_pairing_invitation(
    state_directory: str | os.PathLike[str],
    invitation_id: str,
    *,
    now_epoch: int | None = None,
) -> PairingCredentials:
    """Atomically consume an invitation after a future authenticated handshake."""
    raw_id = _decode_urlsafe(
        invitation_id,
        expected_bytes=INVITATION_ID_BYTES,
        field="invitation identifier",
    )
    return PairingRegistry(state_directory).consume(
        _encode_urlsafe(raw_id),
        now_epoch=now_epoch,
    )
