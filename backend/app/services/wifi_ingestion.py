"""Authenticated, rate-limited Wi-Fi HTTP sensor ingestion security guard."""

from __future__ import annotations

from collections import deque
import hashlib
import hmac
import threading
import time
from typing import Deque, Dict, Tuple

from app.config import Settings, generate_secure_token
from app.database.repositories import ConfigRepository


class WifiSecurityService:
    """Handles Bearer token storage (SHA-256 hash), verification, regeneration, and per-IP rate limiting."""

    def __init__(self, cfg: Settings, config_repo: ConfigRepository) -> None:
        self._cfg = cfg
        self._repo = config_repo
        self._lock = threading.Lock()
        self._rate_buckets: Dict[str, Deque[float]] = {}
        self.auth_failures: int = 0
        self.accepted_count: int = 0
        self.rejected_count: int = 0

        self._token_hash: str = ""
        self._token_preview: str = ""
        self._init_token()

    @staticmethod
    def _hash_token(token: str) -> str:
        return hashlib.sha256(token.encode("utf-8")).hexdigest()

    @staticmethod
    def _preview(token: str) -> str:
        if len(token) <= 8:
            return "****"
        return f"{token[:4]}...{token[-4:]}"

    def _init_token(self) -> None:
        # 1. Explicit env token takes precedence if provided
        env_tok = self._cfg.DEVICE_AUTH_TOKEN.strip()
        if env_tok:
            self._token_hash = self._hash_token(env_tok)
            self._token_preview = self._preview(env_tok)
            self._repo.set_value("wifi_token_hash", self._token_hash)
            self._repo.set_value("wifi_token_preview", self._token_preview)
            return

        # 2. Otherwise check persisted hash in SQLite
        stored_hash = self._repo.get_value("wifi_token_hash")
        stored_preview = self._repo.get_value("wifi_token_preview")
        if stored_hash:
            self._token_hash = stored_hash
            self._token_preview = stored_preview or "****"
            return

        # 3. Generate a fresh secure random token and store only its hash + masked preview
        raw = generate_secure_token()
        self._token_hash = self._hash_token(raw)
        self._token_preview = self._preview(raw)
        self._repo.set_value("wifi_token_hash", self._token_hash)
        self._repo.set_value("wifi_token_preview", self._token_preview)

    @property
    def auth_enabled(self) -> bool:
        stored = self._repo.get_value("wifi_auth_enabled")
        if stored is not None:
            return stored.lower() == "true"
        return self._cfg.WIFI_AUTH_ENABLED

    def set_auth_enabled(self, enabled: bool) -> None:
        self._repo.set_value("wifi_auth_enabled", "true" if enabled else "false")

    @property
    def token_preview(self) -> str:
        with self._lock:
            return self._token_preview

    def regenerate_token(self) -> Tuple[str, str]:
        """Revoke previous token and return (new_plaintext_token, masked_preview) once."""
        new_token = generate_secure_token()
        new_hash = self._hash_token(new_token)
        preview = self._preview(new_token)
        with self._lock:
            self._token_hash = new_hash
            self._token_preview = preview
            self._repo.set_value("wifi_token_hash", new_hash)
            self._repo.set_value("wifi_token_preview", preview)
        return new_token, preview

    def verify_bearer(self, auth_header: str | None) -> Tuple[bool, str]:
        """Verify Authorization: Bearer <token> using constant-time digest comparison."""
        if not self.auth_enabled:
            return True, "Authentication disabled by local configuration."
        if not auth_header:
            with self._lock:
                self.auth_failures += 1
                self.rejected_count += 1
            return False, "Missing Authorization header (expected Bearer token)."
        parts = auth_header.strip().split(" ", 1)
        if len(parts) != 2 or parts[0].lower() != "bearer" or not parts[1].strip():
            with self._lock:
                self.auth_failures += 1
                self.rejected_count += 1
            return False, "Invalid Authorization scheme; expected 'Bearer <token>'."

        presented_hash = self._hash_token(parts[1].strip())
        with self._lock:
            ok = hmac.compare_digest(presented_hash, self._token_hash)
            if not ok:
                self.auth_failures += 1
                self.rejected_count += 1
                return False, "Invalid or revoked device Bearer token."
        return True, "Authenticated."

    def check_rate_limit(self, client_ip: str) -> bool:
        """Sliding 60-second window rate limit per client IP."""
        now = time.monotonic()
        cutoff = now - 60.0
        with self._lock:
            bucket = self._rate_buckets.setdefault(client_ip, deque())
            while bucket and bucket[0] < cutoff:
                bucket.popleft()
            if len(bucket) >= self._cfg.WIFI_RATE_LIMIT_PER_MIN:
                self.rejected_count += 1
                return False
            bucket.append(now)
            return True

    def record_accepted(self) -> None:
        with self._lock:
            self.accepted_count += 1

    def record_rejected(self) -> None:
        with self._lock:
            self.rejected_count += 1
