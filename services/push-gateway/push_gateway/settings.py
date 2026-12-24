"""Settings of the push gateway (docs/push.md §2) and of the wallet tickets it signs
(docs/wallet.md §2).

Secrets come as files, like the onboarding service's: under Compose /run/secrets/apns_key (the
.p8 key from Apple, PEM) and /run/secrets/fcm_service_account (the Firebase service account,
JSON). A missing or empty one turns that platform off: the gateway still starts and answers
503 ``not_configured`` for it. The same for wallet tickets: ``pass_signing_key`` and
``pass_signing_cert`` (Apple, PEM; the certificate followed by Apple's intermediate) and
``google_wallet_service_account`` (JSON) with GOOGLE_WALLET_ISSUER_ID.
"""

from __future__ import annotations

import os
from pathlib import Path

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

SECRETS_DIR = os.environ.get("SECRETS_DIR", "/run/secrets")


class Settings(BaseSettings):
    model_config = SettingsConfigDict(extra="ignore")

    # the address belfries sign in their NIP-98 ``u`` tag (…/v1/send is appended)
    public_url: str = Field(default="https://push.belfry.sh", alias="PUBLIC_URL")
    apns_key_id: str = Field(default="", alias="APNS_KEY_ID")
    apns_team_id: str = Field(default="", alias="APNS_TEAM_ID")
    apns_topic: str = Field(default="sh.belfry.app", alias="APNS_TOPIC")
    # the files; APNS_KEY / FCM_SERVICE_ACCOUNT (the contents) win when set (tests)
    apns_key_path: str = Field(default=f"{SECRETS_DIR}/apns_key", alias="APNS_KEY_PATH")
    fcm_service_account_path: str = Field(
        default=f"{SECRETS_DIR}/fcm_service_account", alias="FCM_SERVICE_ACCOUNT_PATH"
    )
    apns_key: str = Field(default="", alias="APNS_KEY")
    fcm_service_account: str = Field(default="", alias="FCM_SERVICE_ACCOUNT")
    # limits (per hour)
    per_token_hour: int = Field(default=120, alias="LIMIT_PER_TOKEN")
    per_belfry_hour: int = Field(default=10_000, alias="LIMIT_PER_BELFRY")
    # wallet tickets (docs/wallet.md)
    pass_signing_key_path: str = Field(
        default=f"{SECRETS_DIR}/pass_signing_key", alias="PASS_SIGNING_KEY_PATH"
    )
    pass_signing_cert_path: str = Field(
        default=f"{SECRETS_DIR}/pass_signing_cert", alias="PASS_SIGNING_CERT_PATH"
    )
    google_wallet_service_account_path: str = Field(
        default=f"{SECRETS_DIR}/google_wallet_service_account",
        alias="GOOGLE_WALLET_SERVICE_ACCOUNT_PATH",
    )
    pass_signing_key: str = Field(default="", alias="PASS_SIGNING_KEY")
    pass_signing_cert: str = Field(default="", alias="PASS_SIGNING_CERT")
    google_wallet_service_account: str = Field(default="", alias="GOOGLE_WALLET_SERVICE_ACCOUNT")
    google_wallet_issuer_id: str = Field(default="", alias="GOOGLE_WALLET_ISSUER_ID")
    wallet_per_belfry_hour: int = Field(default=1000, alias="WALLET_LIMIT_PER_BELFRY")
    wallet_total_hour: int = Field(default=10_000, alias="WALLET_LIMIT_TOTAL")
    # belfry keys (hex, space or comma separated) that get no wallet ticket signed
    wallet_blocked_keys: str = Field(default="", alias="WALLET_BLOCKED_KEYS")
    log_level: str = Field(default="info", alias="LOG_LEVEL")

    @field_validator("wallet_per_belfry_hour", "wallet_total_hour", mode="before")
    @classmethod
    def _empty_is_the_default(cls, v: object, info: object) -> object:
        """Compose passes every value as text, one that is not set as ""."""
        if isinstance(v, str) and not v.strip():
            return cls.model_fields[info.field_name].default  # type: ignore[attr-defined]
        return v

    def apns_pem(self) -> str:
        return self.apns_key.strip() or _read(self.apns_key_path)

    def fcm_json(self) -> str:
        return self.fcm_service_account.strip() or _read(self.fcm_service_account_path)

    def pass_key_pem(self) -> str:
        return self.pass_signing_key.strip() or _read(self.pass_signing_key_path)

    def pass_cert_pem(self) -> str:
        return self.pass_signing_cert.strip() or _read(self.pass_signing_cert_path)

    def google_wallet_json(self) -> str:
        return self.google_wallet_service_account.strip() or _read(
            self.google_wallet_service_account_path
        )

    @property
    def blocked(self) -> frozenset[str]:
        return frozenset(self.wallet_blocked_keys.replace(",", " ").lower().split())

    def url(self, path: str) -> str:
        return self.public_url.rstrip("/") + path

    @property
    def send_url(self) -> str:
        return self.public_url.rstrip("/") + "/v1/send"


def _read(path: str) -> str:
    try:
        return Path(path).read_text().strip()
    except OSError:
        return ""
