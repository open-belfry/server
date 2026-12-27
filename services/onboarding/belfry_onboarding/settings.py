"""Environment configuration. Names match the contract in docs/slice-1-onboarding.md.

Secrets come as files: under Compose every secret is /run/secrets/<name in lower case>
(infra/docker-compose.yml, "secrets"); an environment variable of the same name wins (tests).
"""

from __future__ import annotations

import datetime as dt
import logging
import os
import re
from typing import Literal

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

log = logging.getLogger(__name__)

MULTI_APP_ORIGIN = "https://app.openbelfry.org"  # docs/multi-app.md

SECRETS_DIR = os.environ.get("SECRETS_DIR", "/run/secrets")


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        secrets_dir=SECRETS_DIR if os.path.isdir(SECRETS_DIR) else None,
    )

    odoo_url: str = Field(default="http://odoo:8069", alias="ODOO_URL")
    odoo_db: str = Field(default="odoo", alias="ODOO_DB")
    odoo_user: str = Field(default="onboarding@belfry.local", alias="ODOO_USER")
    odoo_api_key: str = Field(default="", alias="ODOO_API_KEY")
    # Where people, passes and invites live: "odoo" (the Odoo add-on) or "belfry" (the belfry's
    # own register, one SQLite file: register.py). Empty: Odoo when it has an API key.
    register_mode: str = Field(default="", alias="REGISTER")
    register_path: str = Field(default="/data/register/register.sqlite", alias="REGISTER_PATH")
    # The sender of the belfry's own mails (register mode; Odoo has its own otherwise)
    mail_from: str = Field(default="", alias="MAIL_FROM")

    authentik_url: str = Field(default="http://authentik-server:9000", alias="AUTHENTIK_URL")
    # Authentik as the participant's browser reaches it. The sign-in links authentik
    # returns carry the host the service called, so they are rewritten to this origin.
    authentik_public_url: str = Field(default="http://localhost:9000", alias="AUTHENTIK_PUBLIC_URL")
    # needed with Authentik only (SIGNER=keycast; stewards.check_settings refuses a start without)
    authentik_token: str = Field(default="", alias="AUTHENTIK_TOKEN")
    authentik_source_slug: str = Field(default="pass-bridge", alias="AUTHENTIK_SOURCE_SLUG")
    authentik_user_path: str = Field(default="belfry/participants", alias="AUTHENTIK_USER_PATH")
    # Members of this group may use the Keycast OIDC application (blueprint
    # belfry-keycast-provider); derived from active passes like the relay whitelist.
    authentik_participants_group: str = Field(
        default="belfry-participants", alias="AUTHENTIK_PARTICIPANTS_GROUP"
    )

    # Which signer holds the members' keys: "keycast" (Divine's fork with Belfry's patches) or
    # "belfry" (services/signer, clients/signer.py). The rest of the service talks to either
    # through the same interface (services.keycast). docs/own-signer.md.
    signer: str = Field(default="keycast", alias="SIGNER")
    signer_url: str = Field(default="http://signer:8200", alias="SIGNER_URL")
    # The signer's API token (the secret signer_token); needed with SIGNER=belfry only.
    signer_token: str = Field(default="", alias="SIGNER_TOKEN")
    # Only while the keys are derived again from the custody seed after the signer's volume was
    # lost (restore-keys): lets the service start although the signer holds none of the members
    # the register has (signerguard.check_start). Never for a migration from Keycast.
    signer_recovering: bool = Field(default=False, alias="SIGNER_RECOVERING")
    keycast_url: str = Field(default="http://keycast:3000", alias="KEYCAST_URL")
    # needed with SIGNER=keycast only (stewards.check_settings)
    keycast_admin_token: str = Field(default="", alias="KEYCAST_ADMIN_TOKEN")
    keycast_service_token: str = Field(default="", alias="KEYCAST_SERVICE_TOKEN")
    # Sent as the Host header to Keycast (tenant = Host); must be in ALLOWED_TENANT_DOMAINS.
    keycast_tenant_domain: str | None = Field(default=None, alias="KEYCAST_TENANT_DOMAIN")

    # Community relay (ws:// or wss://). Empty: no kind-0 profile is published at provisioning.
    relay_url: str = Field(default="", alias="RELAY_URL")
    # The same relay as Nostr clients reach it (wss://relay.<domain>); written into the
    # participant's relay lists (kinds 10002 and 10050). Empty: RELAY_URL.
    community_relay_public_url: str = Field(default="", alias="COMMUNITY_RELAY_URL")
    # Domain of the NIP-05 names (member number @ domain); Keycast serves nostr.json for it.
    nip05_domain: str = Field(default="belfry.local", alias="NIP05_DOMAIN")
    # Relay whitelist (Phase 2): the rnostr config is rendered from RELAY_CONFIG_TEMPLATE into
    # RELAY_CONFIG_PATH with the pubkeys of all active passes. Empty path: no whitelist sync.
    relay_config_path: str = Field(default="", alias="RELAY_CONFIG_PATH")
    relay_config_template: str = Field(
        default="/relay-template/rnostr.toml", alias="RELAY_CONFIG_TEMPLATE"
    )
    # Comma-separated hex pubkeys always on the whitelist (Belfry's own keys, stewards).
    relay_extra_pubkeys: str = Field(default="", alias="RELAY_EXTRA_PUBKEYS")
    # the vote service's polls key (its notes on polls and results); whitelisted like the above
    polls_pubkey: str = Field(default="", alias="POLLS_PUBKEY")

    # Validity of the one-time sign-in link mailed at activation (authentik flow token), in days.
    login_link_days: int = Field(default=7, alias="LOGIN_LINK_DAYS")

    # Phase 3: pass certificates. Empty ISSUER_URL disables claim offers and the status list.
    issuer_url: str = Field(default="", alias="ISSUER_URL")  # walt.id Issuer2 management API
    # The issuer as wallets see it; the credential's iss is <this>/openid4vci.
    issuer_public_url: str = Field(default="http://localhost:7005", alias="ISSUER_PUBLIC_URL")
    issuer_profile: str = Field(default="villagePass", alias="ISSUER_PROFILE")
    # A claim offer (pre-authorized code) is minted when the claim page is opened and lives
    # this long; Issuer2 keeps offers in memory only.
    offer_expiry_seconds: int = Field(default=600, alias="OFFER_EXPIRY_SECONDS")
    verifier_url: str = Field(default="", alias="VERIFIER_URL")  # walt.id Verifier2, internal
    # This service as the browser sees it: claim pages, door, bridge, status list, vct.
    public_url: str = Field(default="http://localhost:8100", alias="PUBLIC_URL")
    # The start page's address (https://<domain>): this service's landing page, also served on the
    # apex; PUBLIC_URL's own "/" forwards there. Empty: the landing page stays on PUBLIC_URL.
    site_url: str = Field(default="", alias="SITE_URL")
    # The community's homepage on the apex (homepage.py): empty = the start page above; an
    # https:// URL = that website through a proxy; "nsite" = the site published with the homepage
    # key (homepage-publish); "nsite:<npub>[/<name>]" = another key's nsite (NIP-5A).
    homepage: str = Field(default="", alias="HOMEPAGE")
    # belfry.<domain> (console.py): the belfry's own page, status and members; empty: off
    console_url: str = Field(default="", alias="CONSOLE_URL")
    # dropbox.<domain> (drops.py, docs/dropbox.md): the host of the drop boxes,
    # https://dropbox.<domain>/<token>. Empty: off, the pages stay on PUBLIC_URL (/drop/<token>).
    # Only used by a belfry with its own sign-in (PASS_SIGNIN=belfry).
    dropbox_url: str = Field(default="", alias="DROPBOX_URL")
    # members.<domain> (membersite.py, docs/members-site.md): the members-only part of the
    # website. Empty: off (no host, nothing in belfry.json, the publish API answers 404). Only
    # used by a belfry with its own sign-in (PASS_SIGNIN=belfry). The pages themselves are kept
    # in MEMBERS_SITE_DIR (infra/data/members-site on the box); empty: nowhere, the default page.
    members_url: str = Field(default="", alias="MEMBERS_URL")
    members_site_dir: str = Field(default="", alias="MEMBERS_SITE_DIR")

    @field_validator("members_url", "members_site_dir", mode="before")
    @classmethod
    def _members_text(cls, v: object) -> str:
        """Docker passes environment values as text; an empty or blank one is "off"."""
        return str(v or "").strip()

    # The console's Website page with the versions of the website, going back to one, and
    # "Publish a new version" (websitepage.py, docs/website-versions.md, SRV-143). Off: the page
    # as it was before.
    website_versions: bool = Field(default=False, alias="WEBSITE_VERSIONS")

    @field_validator("website_versions", mode="before")
    @classmethod
    def _website_versions(cls, v: object) -> bool:
        """Docker passes environment values as text: "1" is on; "0", an empty one: off."""
        return str(v or "").strip().lower() in ("1", "true", "yes", "on")

    # The look of the pages (theme.py): one base look, Belfry's (THEME is not read here; the
    # host's `belfry apply` derives OSV_APPS and PASS_SIGNIN from it once), and the community's
    # own files (custom.css, logo, theme.json) in THEME_DIR (infra/data/theme).
    theme: str = Field(default="", alias="THEME")
    theme_dir: str = Field(default="/belfry-theme", alias="THEME_DIR")
    # The code shown at /git (gitview.py): nostr://<npub>/<relay>/<identifier> (ngit) or an
    # https:// git URL; empty = no /git.
    git_repo: str = Field(default="", alias="GIT_REPO")
    # name@domain sign-in (sessions.py): the open relay apps reach the belfry on (the bunker
    # relay, internal URL); its public URLs are BUNKER_PUBLIC_RELAYS (bunker_relays)
    session_relay_url: str = Field(default="", alias="SESSION_RELAY_URL")
    # belfry.<domain>/setup (setup.py): pending.env, code.json and status.json (infra/data/setup)
    setup_dir: str = Field(default="/belfry-setup", alias="SETUP_DIR")
    # the installed static apps (infra/data/apps, read-only), listed at apps.<domain>/ (appshome.py)
    apps_dir: str = Field(default="/belfry-apps", alias="APPS_DIR")
    # Open Source Village's app suite on chat., calendar., vote., … (compose profile osv-apps)
    osv_apps: bool = Field(default=False, alias="OSV_APPS")
    # the ones of that suite an admin added (appshome.EXTRAS keys, space-separated)
    extra_apps: str = Field(default="", alias="EXTRA_APPS")
    # The belfry's other domains that redirect to this one (docs/domains.md, domains.py): names,
    # space- or comma-separated. The proxy's file is written from the same setting by the host.
    redirect_domains: str = Field(default="", alias="REDIRECT_DOMAINS")
    # Domains that also answer: older names of this belfry (docs/domains.md, "The primary
    # switch"). Apps, relays, mail and the API keep working on them; their pages redirect.
    # Names, space- or comma-separated; written by `belfry domains primary` on the host.
    also_domains: str = Field(default="", alias="ALSO_DOMAINS")
    # the pass pages' sign-in: belfry (own e-mail + code page, passlogin.py) or authentik
    pass_signin: str = Field(default="belfry", alias="PASS_SIGNIN")
    # /changelog (community.py): written by infra/scripts/changelog.sh on the host, mounted here
    changelog_path: str = Field(default="/belfry-changelog/changelog.json", alias="CHANGELOG_PATH")
    # Where nsite manifests are looked up besides the community relay (space or comma separated).
    homepage_relays: str = Field(default="", alias="HOMEPAGE_RELAYS")
    # The community's Blossom server inside Compose: reads (blobs) and the gate (uploads).
    homepage_blossom_url: str = Field(default="http://blossom:3000", alias="HOMEPAGE_BLOSSOM_URL")
    homepage_upload_url: str = Field(default="http://blossom-gate", alias="HOMEPAGE_UPLOAD_URL")
    # secret belfry_nsec (hex): the belfry's own Nostr key (publishes the homepage nsite); the
    # relay whitelist and the Blossom gate let its pubkey in.
    belfry_nsec: str = Field(default="", alias="BELFRY_NSEC")
    # Push notifications to the phone apps (push.py, docs/push.md): the push gateway that holds
    # the publisher's APNs and FCM credentials; requests are signed with the belfry key. Empty:
    # no push (the devices API still answers).
    push_gateway_url: str = Field(default="https://push.belfry.sh", alias="PUSH_GATEWAY_URL")
    # E-mail as messages (mail.py): <username>@<domain> and <channel>@<domain> receive mail
    # (the mail-in service on port 25 hands it over); members answer as <username>@<domain>
    # through the same SMTP server Odoo uses. MAIL_IN=0 turns both off.
    mail_in: bool = Field(default=True, alias="MAIL_IN")
    mail_max_bytes: int = Field(default=15_000_000, alias="MAIL_MAX_BYTES")
    # Faces for e-mail correspondents (mailfaces.py): the belfry asks Gravatar for the picture
    # of an outside address, by its hash, and keeps it. AVATARS=0: never asks (apps draw initials).
    avatars: bool = Field(default=True, alias="AVATARS")
    # docs/sealed.md §5.7: a device that signed in adds itself to the person's devices. Off until
    # every released app reads such a roster (a client that doesn't would stay on the old head).
    sealed_self_join: bool = Field(default=False, alias="SEALED_SELF_JOIN")
    # docs/encrypted.md §12: the format apps write in encrypted conversations, given in
    # belfry.json "encrypted": 1 (docs/sealed.md) or 3 (a key per conversation). One way.
    encrypted_format: int = Field(default=1, alias="ENCRYPTED_FORMAT")
    # docs/expenses.md §5: apps may offer to turn expenses on here (belfry.json "expenses": true);
    # off until the belfry's own chat and the released phone apps show them
    expenses: bool = Field(default=False, alias="EXPENSES")

    @field_validator("expenses", mode="before")
    @classmethod
    def _on_or_off(cls, v: object) -> bool:
        """Text from the environment: anything but a clear yes is off, never a service that
        does not start."""
        text = str(v if v is not None else "").strip().lower()
        if text not in ("", "0", "1", "true", "false", "yes", "no", "on", "off"):
            log.warning("EXPENSES is not 1 or 0: expenses stay off here")
        return text in ("1", "true", "yes", "on")

    @field_validator("encrypted_format", mode="before")
    @classmethod
    def _one_or_three(cls, v: object) -> int:
        """Docker passes environment values as text: "1" and "3" are the only ones."""
        n = int(str(v).strip() or 1)
        if n not in (1, 3):
            raise ValueError("ENCRYPTED_FORMAT must be 1 or 3")
        return n

    # docs/outside-messages.md: any Nostr client writes to a member at their name@domain
    # (NIP-17, NIP-04), the belfry in between. "1" / "0"; needs ENCRYPTED_FORMAT=3.
    outside_messages: bool = Field(default=False, alias="OUTSIDE_MESSAGES")
    # The public relays members are found and written to on: wss:// addresses, spaces or commas.
    outside_relays: str = Field(
        default="wss://relay.damus.io wss://nos.lol wss://relay.primal.net",
        alias="OUTSIDE_RELAYS",
    )

    @field_validator("outside_messages", mode="before")
    @classmethod
    def _on_only_when_asked(cls, v: object) -> object:
        """Docker passes environment values as text; an empty one is the default (off): a
        belfry turns this on once its members' apps know outside conversations."""
        if isinstance(v, str):
            return v.strip().lower() in ("1", "true", "yes", "on")
        return v

    # docs/imap.md: members read and send their mail with a mail app (IMAP + SMTP). "1" / "0",
    # default off: no Dovecot container (compose profile imap), nothing in belfry.json.
    imap: bool = Field(default=False, alias="IMAP")
    # the host mail apps connect to (Caddy's certificate for it); empty = the domain
    imap_host: str = Field(default="", alias="IMAP_HOST")
    imap_lmtp: str = Field(default="dovecot:24", alias="IMAP_LMTP")
    imap_doveadm_url: str = Field(default="http://dovecot:8080", alias="IMAP_DOVEADM_URL")
    # doveadm's API key (secret imap_doveadm_key, shared only with Dovecot; never the hook
    # token, which mail-in and mail-submit also hold). Empty: no doveadm call is made.
    imap_doveadm_key: str = Field(default="", alias="IMAP_DOVEADM_KEY")
    # each mailbox's size limit (Dovecot's quota plugin): a number with K, M, G or T
    imap_quota: str = Field(default="2G", alias="IMAP_QUOTA")

    @field_validator("imap_quota", mode="before")
    @classmethod
    def _imap_quota(cls, v: object) -> object:
        """A size Dovecot reads (2G, 500M…); anything else: the default 2G."""
        text = str(v or "").strip().upper()
        return text if re.fullmatch(r"[1-9][0-9]{0,5}[KMGT]?", text) else "2G"

    @field_validator("imap", mode="before")
    @classmethod
    def _imap_text(cls, v: object) -> object:
        """Docker passes environment values as text; empty = off."""
        if isinstance(v, str):
            return v.strip().lower() in ("1", "true", "yes", "on")
        return v

    # docs/encrypted.md §3: the belfry publishes every account's device list (kind 8570,
    # devices.py). Off: nothing is published.
    device_lists: bool = Field(default=False, alias="DEVICE_LISTS")
    # Agents the belfry runs (docs/belfry-agents.md §1a): the model offered first, the list a
    # steward picks from (OpenRouter ids, spaces or commas), a daily call cap per agent, the most
    # tokens per answer, and how often the runner looks for new messages (0: the runner is off).
    agents_model: str = Field(default="anthropic/claude-haiku-4.5", alias="AGENTS_MODEL")
    agents_models: str = Field(
        default="anthropic/claude-haiku-4.5 anthropic/claude-sonnet-4.5 openai/gpt-4o-mini",
        alias="AGENTS_MODELS",
    )
    agents_daily_calls: int = Field(default=200, alias="AGENTS_DAILY_CALLS")
    agents_max_tokens: int = Field(default=800, alias="AGENTS_MAX_TOKENS")
    agents_poll_seconds: int = Field(default=15, alias="AGENTS_POLL_SECONDS")

    @field_validator(
        "agents_daily_calls", "agents_max_tokens", "agents_poll_seconds", mode="before"
    )
    @classmethod
    def _agents_number(cls, v: object, info) -> object:
        """Docker passes environment values as text; an empty one is the default."""
        if isinstance(v, str):
            v = v.strip()
            if not v:
                return {"agents_daily_calls": 200, "agents_max_tokens": 800}.get(
                    info.field_name, 15
                )
            v = int(v)
        if isinstance(v, int) and v < 0:
            raise ValueError("must be 0 or more")
        return v

    # The 5-minute check of port 25 from outside (mailcheck.py): "" = when the MX points here
    # (or a check ever passed), "1" = always (the domain itself without an MX), "0" = never.
    mailcheck: str = Field(default="", alias="MAILCHECK")
    smtp_host: str = Field(default="", alias="SMTP_HOST")
    smtp_port: int = Field(default=587, alias="SMTP_PORT")
    smtp_user: str = Field(default="", alias="SMTP_USER")
    smtp_encryption: str = Field(default="starttls", alias="SMTP_ENCRYPTION")
    smtp_password: str = Field(default="", alias="SMTP_PASSWORD")
    # The belfry's own tests (selftests.py, docs/tests.md) run by themselves before a new
    # version of the website goes live ("website"), before an update ("update"), and before
    # and after a `belfry apply` that brings other code ("deploy"); a failed blocking test
    # stops what it runs before. Space or comma separated; "all"; "off": only by hand.
    tests_before: str = Field(default="website update deploy", alias="TESTS_BEFORE")
    # Tests described in words (testagent.py, docs/tests.md §8). The tests' browser: a headless
    # Chromium's DevTools address (compose profile tests-browser; empty: none, the belfry's
    # test agent's tests are skipped). The limits of one run of the belfry's test agent, as
    # text (empty: the default): turns of the model (25), seconds (180), tokens (150000),
    # US dollars (0.50); and how long the belfry waits for a steward's own agent (300 s).
    tests_browser_url: str = Field(default="", alias="TESTS_BROWSER_URL")
    tests_agent_model: str = Field(default="", alias="TESTS_AGENT_MODEL")
    tests_agent_steps: str = Field(default="", alias="TESTS_AGENT_STEPS")
    tests_agent_seconds: str = Field(default="", alias="TESTS_AGENT_SECONDS")
    tests_agent_tokens: str = Field(default="", alias="TESTS_AGENT_TOKENS")
    tests_agent_cost: str = Field(default="", alias="TESTS_AGENT_COST")
    tests_agent_wait: str = Field(default="", alias="TESTS_AGENT_WAIT")
    # A notice on every page during a test run ("Test run: no real money …"); empty: none.
    test_run_notice: str = Field(default="", alias="TEST_RUN_NOTICE")
    # Tokens (decision 2026-10-24): Belfry's Cashu mint (cdk-mintd, no monetary value). MINT_URL is
    # the mint inside Compose (minting is only reachable there); empty turns tokens off.
    mint_url: str = Field(default="", alias="MINT_URL")
    mint_public_url: str = Field(default="http://localhost:3338", alias="MINT_PUBLIC_URL")
    mint_unit: str = Field(default="osv", alias="MINT_UNIT")
    tokens_per_day: int = Field(default=50, alias="TOKENS_PER_DAY")
    wallet_public_url: str = Field(default="http://localhost:3400", alias="WALLET_PUBLIC_URL")
    # The landing page's links (pass.<domain>/); empty hides the link.
    apps_public_url: str = Field(default="", alias="APPS_PUBLIC_URL")
    chat_public_url: str = Field(default="", alias="CHAT_PUBLIC_URL")
    calendar_public_url: str = Field(default="", alias="CALENDAR_PUBLIC_URL")
    # The community's name and the other public addresses, for /.well-known/belfry.json
    # (discovery.py): what an app needs to connect to this Belfry. Empty ones are left out.
    community_name: str = Field(default="", alias="COMMUNITY_NAME")
    odoo_public_url: str = Field(default="", alias="ODOO_PUBLIC_URL")
    groups_relay_public_url: str = Field(default="", alias="GROUPS_RELAY_URL")
    bunker_relays: str = Field(default="", alias="BUNKER_PUBLIC_RELAYS")
    blossom_public_url: str = Field(default="", alias="BLOSSOM_PUBLIC_URL")
    # Origins (comma separated, or *) whose pages may call the JSON APIs (/api/*) from the
    # browser. The APIs take no cookies, only NIP-98 headers. Empty: same origin only.
    api_cors_origins: str = Field(default="", alias="API_CORS_ORIGINS")
    # docs/multi-app.md: the one address an admin can accept for the web app of all of a person's
    # communities (multiapp.py; the switch is the register's). Not a list and no wildcard.
    multi_app_origin: str = Field(default=MULTI_APP_ORIGIN, alias="MULTI_APP_ORIGIN")

    @field_validator("multi_app_origin", mode="before")
    @classmethod
    def _one_https_host(cls, v: object) -> str:
        """Text from the environment: empty is the default. https and a host name only, as a
        browser sends it; anything else is "" (nothing can be accepted), never a service that
        does not start."""
        text = str(v or "").strip()
        if not text:
            return MULTI_APP_ORIGIN
        label = r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?"
        address = rf"https://(?:{label}\.)+[a-z][a-z0-9-]*[a-z0-9]"
        if len(text) <= 200 and re.fullmatch(address, text):
            return text
        log.warning("MULTI_APP_ORIGIN is not https://<host>: the app can't be accepted here")
        return ""

    # status_list.uri in the credential, as the verifier reaches it (Compose: service name).
    status_list_url: str = Field(default="", alias="STATUS_LIST_URL")
    # How long verifiers may cache the status list (ttl claim and Cache-Control max-age), in
    # seconds: the longest a revocation takes to reach the door. Low locally for the smoke test.
    status_list_ttl: int = Field(default=300, alias="STATUS_LIST_TTL")
    issuer_jwk_path: str = Field(default="", alias="ISSUER_JWK_PATH")
    issuer_x5c_path: str = Field(default="", alias="ISSUER_X5C_PATH")
    bridge_jwk_path: str = Field(default="", alias="BRIDGE_JWK_PATH")
    # The EUDI registrar's access and registration certificates (eudi.py); empty or without
    # wrpac.jwk.json: the issuer metadata is signed with the issuer key, no verifier_info.
    eudi_dir: str = Field(default="", alias="EUDI_DIR")
    # The OIDC client Authentik's pass-bridge source uses (blueprint belfry-pass-bridge-source).
    bridge_client_id: str = Field(default="belfry-authentik", alias="BRIDGE_CLIENT_ID")
    bridge_client_secret: str = Field(default="", alias="BRIDGE_CLIENT_SECRET")

    @property
    def vct(self) -> str:
        return self.public_url.rstrip("/") + "/vct/village-pass/v1"

    @property
    def credential_issuer(self) -> str:
        return self.issuer_public_url.rstrip("/") + "/openid4vci"

    @property
    def effective_status_list_url(self) -> str:
        return self.status_list_url or self.public_url.rstrip("/") + "/status/1"

    # Blossom gate: hostnames (host[:port], lower case) a BUD-11 "server" tag may name; empty
    # accepts any. The gate itself (infra/blossom/Caddyfile) calls GET /blossom/auth.
    blossom_hosts: str = Field(default="", alias="BLOSSOM_HOSTS")

    hook_token: str = Field(alias="HOOK_TOKEN")

    # Accounting elsewhere (accounting.py): the organisation that sells the tickets books each
    # one in its own Odoo (JSON-2 API, Odoo Online too). Empty URL or key: Belfry's own invoice
    # is the buyer's. Ids are the issuer's records; `accounting-check` lists the candidates.
    accounting_odoo_url: str = Field(default="", alias="ACCOUNTING_ODOO_URL")
    accounting_odoo_db: str = Field(default="", alias="ACCOUNTING_ODOO_DB")
    accounting_odoo_api_key: str = Field(default="", alias="ACCOUNTING_ODOO_API_KEY")
    # Its name, in the activation mail ("Your invoice comes from ..."); bootstrap tells Odoo.
    accounting_issuer: str = Field(default="", alias="ACCOUNTING_ISSUER")
    # Pass tier -> product, "*" for any other line: e.g. "day=11,week=12,full=13,*=14"
    accounting_products: str = Field(default="", alias="ACCOUNTING_PRODUCTS")
    # The day tickets a pass given away "any day" can become (gifts.py, docs/sales.md §16), when
    # the console's own setting is empty: their d tags, separated by commas or spaces
    sales_day_tickets: str = Field(default="", alias="SALES_DAY_TICKETS")
    # One address copied (Cc) on every sales mail to a buyer (salesmail.py, docs/sales.md §5),
    # when the console's own setting is empty. Empty: no copy
    sales_mail_cc: str = Field(default="", alias="SALES_MAIL_CC")
    accounting_tax_included: str = Field(default="", alias="ACCOUNTING_TAX_INCLUDED")
    accounting_tax_excluded: str = Field(default="", alias="ACCOUNTING_TAX_EXCLUDED")
    # Payment journals: Stripe's payouts, and payments stewards mark by hand (empty: left open)
    accounting_journal: str = Field(default="", alias="ACCOUNTING_JOURNAL")
    accounting_manual_journal: str = Field(default="", alias="ACCOUNTING_MANUAL_JOURNAL")
    # The issuer's invoice ref: this prefix and Belfry's invoice number (the idempotency key)
    accounting_ref_prefix: str = Field(default="Belfry ", alias="ACCOUNTING_REF_PREFIX")
    # The issuer's Odoo mails its invoice (and credit note) to the buyer
    accounting_send: bool = Field(default=True, alias="ACCOUNTING_SEND")
    stripe_webhook_secret: str = Field(default="", alias="STRIPE_WEBHOOK_SECRET")

    event_start: dt.date = Field(default=dt.date(2027, 1, 25), alias="EVENT_START")
    event_end: dt.date = Field(default=dt.date(2027, 1, 31), alias="EVENT_END")
    # Volunteers' passes (volunteer.py): from EVENT_START, this many days, unless a steward set
    # the pass's dates.
    volunteer_days: int = Field(default=14, alias="VOLUNTEER_DAYS")

    # Programme sync (programme.py, `python -m belfry_onboarding sync-programme`): the website's
    # programme grid and the rooms' public Google calendars as public calendar events, signed
    # with the programme key (secret programme_nsec, hex; the relay whitelist adds its pubkey).
    programme_nsec: str = Field(default="", alias="PROGRAMME_NSEC")

    # The groups relay's member API (groups_members.py), synced with the relay whitelist; signed
    # with the groups API key (secret groups_api_nsec, hex). Empty URL or key: no sync.
    # Morning digest of the announcements channel to its e-mail followers (followers.py): sent
    # once a day after this hour, local time in this zone.
    digest_hour: int = Field(default=8, alias="DIGEST_HOUR")
    digest_tz: str = Field(default="Europe/Brussels", alias="DIGEST_TZ")
    groups_api_url: str = Field(default="", alias="GROUPS_API_URL")
    # The git server's members file (git_members.py), written with the relay whitelist; the git
    # server (ngit-grasp, git.<domain>) re-reads it. Empty: no git server.
    git_members_path: str = Field(default="", alias="GIT_MEMBERS_PATH")
    # The git server as clients reach it (discovery, the skill); empty: none.
    git_public_url: str = Field(default="", alias="GIT_PUBLIC_URL")
    groups_api_nsec: str = Field(default="", alias="GROUPS_API_NSEC")
    programme_schedule_url: str = Field(
        default="https://opensourcevillage.org/schedule.json", alias="PROGRAMME_SCHEDULE_URL"
    )
    programme_site_url: str = Field(
        default="https://opensourcevillage.org", alias="PROGRAMME_SITE_URL"
    )
    programme_rooms_url: str = Field(
        default="https://raw.githubusercontent.com/commonshub/commonshub.brussels/main/src/settings/rooms.json",
        alias="PROGRAMME_ROOMS_URL",
    )
    # The times of the website's slots (it names only morning, afternoon and evening).
    programme_slots: str = Field(
        default="morning=09:30-12:30,afternoon=14:00-18:00,evening=18:30-21:30",
        alias="PROGRAMME_SLOTS",
    )
    programme_timezone: str = Field(default="Europe/Brussels", alias="PROGRAMME_TIMEZONE")
    programme_venue: str = Field(
        default="Commons Hub Brussels, Rue de la Madeleine 51, 1000 Brussels",
        alias="PROGRAMME_VENUE",
    )

    # Not in the contract: when true, a posted invoice with payment_state paid/in_payment but no
    # payment.transaction at all (a payment registered by hand in Odoo) is accepted. Off by
    # default so that the contract's "done transaction with provider_reference" rule applies.
    allow_manual_payments: bool = Field(default=False, alias="ALLOW_MANUAL_PAYMENTS")

    # Steward pages (/steward, steward.py): Authentik application belfry-steward. Without the
    # client secret and the session secret the pages answer 503.
    steward_oidc_client_id: str = Field(default="belfry-steward", alias="STEWARD_OIDC_CLIENT_ID")
    steward_oidc_client_secret: str = Field(default="", alias="STEWARD_OIDC_CLIENT_SECRET")
    steward_session_secret: str = Field(default="", alias="STEWARD_SESSION_SECRET")
    steward_session_hours: int = Field(default=12, alias="STEWARD_SESSION_HOURS")
    steward_group: str = Field(default="belfry-stewards", alias="STEWARD_GROUP")

    # The pass on the phone (/me, /check, mypass.py): Authentik application belfry-pass, and the
    # key of the session cookie and the QR codes. Without both the pages answer 503.
    pass_page_oidc_client_id: str = Field(default="belfry-pass", alias="PASS_PAGE_OIDC_CLIENT_ID")
    pass_page_oidc_client_secret: str = Field(default="", alias="PASS_PAGE_OIDC_CLIENT_SECRET")
    pass_page_secret: str = Field(default="", alias="PASS_PAGE_SECRET")
    pass_page_session_days: int = Field(default=14, alias="PASS_PAGE_SESSION_DAYS")

    # Pass info for the community apps (Keycast's "Your pass" card): bearer token of
    # GET /admin/partners/<id>/pass. Empty: the endpoint answers 503.
    pass_info_token: str = Field(default="", alias="PASS_INFO_TOKEN")

    # Public forms (formguard.py, docs/public-forms.md): the most confirmation mails a day (UTC)
    # to addresses no account here holds (0: none at all), and whether the website's and the
    # apps' own calls must carry a proof of work too (the belfry's own pages always do).
    confirm_mails_per_day: int = Field(default=100, alias="CONFIRM_MAILS_PER_DAY")
    form_proof_required: bool = Field(default=False, alias="FORM_PROOF_REQUIRED")

    @field_validator("confirm_mails_per_day", mode="before")
    @classmethod
    def _confirm_mails(cls, v: object) -> object:
        """Docker passes environment values as text; an empty one is the default."""
        if isinstance(v, str):
            v = int(v.strip() or 100)
        if isinstance(v, int) and v < 0:
            raise ValueError("CONFIRM_MAILS_PER_DAY must be 0 or more")
        return v

    @field_validator("form_proof_required", mode="before")
    @classmethod
    def _form_proof_text(cls, v: object) -> object:
        """Docker passes environment values as text; empty = off."""
        if isinstance(v, str):
            return v.strip().lower() in ("1", "true", "yes", "on")
        return v

    log_level: str = Field(default="info", alias="LOG_LEVEL")
    reconcile_days: int = Field(default=30, alias="RECONCILE_DAYS")


def uses_register(settings: Settings) -> bool:
    """True when the belfry keeps its own register instead of Odoo (register.py)."""
    mode = (settings.register_mode or "").strip().lower()
    return mode == "belfry" or (mode != "odoo" and not settings.odoo_api_key)
