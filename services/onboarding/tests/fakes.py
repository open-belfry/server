"""In-memory stand-ins for Authentik, Keycast, the signer, relays and the seller's Odoo, and the
register with test handles (TestRegister). They support only what the code calls."""

from __future__ import annotations

import hashlib
import json
import re
from typing import Any

import httpx
import respx
from coincurve import PrivateKey

from belfry_onboarding.clients.odoo import OdooError
from belfry_onboarding.register import Register


class FakeAuthentik:
    """respx routes for the Authentik calls the service makes; counts calls."""

    def __init__(self, router: respx.MockRouter, base_url: str = "http://authentik.test"):
        self.users: list[dict[str, Any]] = []
        self.connections: list[dict[str, Any]] = []
        self.user_creates = 0
        self.connection_creates = 0
        # authentik 2026.8.5 refuses API-created source connections; set to emulate that.
        self.reject_connections = False
        # Groups by name -> {"pk": uuid, "members": set of user pks}; the blueprint creates
        # belfry-participants, so it exists unless a test deletes it.
        self.groups: dict[str, dict[str, Any]] = {
            "belfry-participants": {"pk": "0000-participants", "members": set()}
        }
        self.group_calls: list[tuple[str, str, int]] = []
        # Account-setup (recovery) links: (user pk, token_duration) per call; the link carries
        # this fake's own origin, like authentik builds it from the request host.
        self.recovery_links: list[tuple[int, str]] = []
        # Emulate a brand without a recovery flow (blueprint belfry-account-setup-flow missing).
        self.recovery_flow_missing = False
        base = base_url.rstrip("/")
        self.base = base
        router.post(url__regex=rf"{re.escape(base)}/api/v3/core/users/(?P<pk>\d+)/recovery/").mock(
            side_effect=self._recovery_link
        )
        router.get(f"{base}/api/v3/core/groups/").mock(side_effect=self._list_groups)
        router.post(
            url__regex=rf"{re.escape(base)}/api/v3/core/groups/(?P<gpk>[^/]+)/(?P<op>add_user|remove_user)/"
        ).mock(side_effect=self._group_member)
        router.get(f"{base}/api/v3/core/users/").mock(side_effect=self._list_users)
        router.post(f"{base}/api/v3/core/users/").mock(side_effect=self._create_user)
        router.get(f"{base}/api/v3/sources/user_connections/oauth/").mock(
            side_effect=self._list_connections
        )
        router.post(f"{base}/api/v3/sources/user_connections/oauth/").mock(
            side_effect=self._create_connection
        )

    def _recovery_link(self, request: httpx.Request, pk: str) -> httpx.Response:
        if self.recovery_flow_missing:
            return httpx.Response(400, json={"non_field_errors": "No recovery flow set."})
        if not any(u["pk"] == int(pk) for u in self.users):
            return httpx.Response(404, json={"detail": "Not found."})
        body = json.loads(request.content or b"{}")
        self.recovery_links.append((int(pk), body.get("token_duration", "hours=1")))
        token = f"tok{len(self.recovery_links):03d}"
        return httpx.Response(
            200, json={"link": f"{self.base}/if/flow/belfry-account-setup/?flow_token={token}"}
        )

    def _list_users(self, request: httpx.Request) -> httpx.Response:
        params = request.url.params
        results = self.users
        if "attributes" in params:
            wanted = json.loads(params["attributes"])
            results = [
                u for u in results if all(u["attributes"].get(k) == v for k, v in wanted.items())
            ]
        if "email" in params:
            results = [u for u in results if u.get("email") == params["email"]]
        if "groups_by_name" in params:
            members = self.groups.get(params["groups_by_name"], {}).get("members", set())
            results = [u for u in results if u["pk"] in members]
        return httpx.Response(
            200, json={"pagination": {"count": len(results), "next": 0}, "results": results}
        )

    def members(self, name: str = "belfry-participants") -> set[int]:
        return set(self.groups[name]["members"])

    def _list_groups(self, request: httpx.Request) -> httpx.Response:
        name = request.url.params.get("name")
        results = [{"pk": g["pk"], "name": n} for n, g in self.groups.items() if name in (None, n)]
        return httpx.Response(200, json={"pagination": {"count": len(results)}, "results": results})

    def _group_member(self, request: httpx.Request, gpk: str, op: str) -> httpx.Response:
        group = next((g for g in self.groups.values() if g["pk"] == gpk), None)
        user_pk = json.loads(request.content)["pk"]
        if group is None or not any(u["pk"] == user_pk for u in self.users):
            return httpx.Response(404, json={"detail": "Not found."})
        self.group_calls.append((op, gpk, user_pk))
        if op == "add_user":
            group["members"].add(user_pk)
        else:
            group["members"].discard(user_pk)
        return httpx.Response(204)

    def _create_user(self, request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        if any(u["username"] == body["username"] for u in self.users):
            return httpx.Response(
                400, json={"username": ["user with this username already exists."]}
            )
        user = {"pk": len(self.users) + 1, **body}
        self.users.append(user)
        self.user_creates += 1
        return httpx.Response(201, json=user)

    def _list_connections(self, request: httpx.Request) -> httpx.Response:
        params = request.url.params
        results = [
            c
            for c in self.connections
            if str(c["user"]) == params.get("user") and c["source"] == params.get("source__slug")
        ]
        return httpx.Response(200, json={"pagination": {"count": len(results)}, "results": results})

    def _create_connection(self, request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        if self.reject_connections:
            return httpx.Response(400, json={"source": ["Object with slug= does not exist."]})
        conn = {"pk": len(self.connections) + 1, **body}
        self.connections.append(conn)
        self.connection_creates += 1
        return httpx.Response(201, json=conn)


def nip04_encrypt(secret: bytes, peer: str, text: str) -> str:
    """NIP-04 (AES-256-CBC under the ECDH x coordinate), for the fake signer and test clients."""
    import base64
    import os

    from coincurve import PublicKey
    from cryptography.hazmat.primitives import padding
    from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

    key = PublicKey(b"\x02" + bytes.fromhex(peer)).multiply(secret).format(compressed=True)[1:33]
    iv = os.urandom(16)
    pad = padding.PKCS7(128).padder()
    data = pad.update(text.encode()) + pad.finalize()
    enc = Cipher(algorithms.AES(key), modes.CBC(iv)).encryptor()
    ct = enc.update(data) + enc.finalize()
    return base64.b64encode(ct).decode() + "?iv=" + base64.b64encode(iv).decode()


def nip04_decrypt(secret: bytes, peer: str, payload: str) -> str:
    import base64

    from coincurve import PublicKey
    from cryptography.hazmat.primitives import padding
    from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

    ct, iv = payload.split("?iv=")
    key = PublicKey(b"\x02" + bytes.fromhex(peer)).multiply(secret).format(compressed=True)[1:33]
    dec = Cipher(algorithms.AES(key), modes.CBC(base64.b64decode(iv))).decryptor()
    data = dec.update(base64.b64decode(ct)) + dec.finalize()
    unpad = padding.PKCS7(128).unpadder()
    return (unpad.update(data) + unpad.finalize()).decode()


def real_crypt(secret: bytes, method: str, peer: str, text: str) -> str:
    """What a signer holding SECRET answers to a NIP-46 encryption method."""
    from belfry_onboarding.nip46check import conversation_key, nip44_decrypt, nip44_encrypt

    if method.startswith("nip44"):
        conv = conversation_key(secret, bytes.fromhex(peer))
        if method.endswith("encrypt"):
            return nip44_encrypt(conv, text)
        return nip44_decrypt(conv, text)
    if method.endswith("encrypt"):
        return nip04_encrypt(secret, peer, text)
    return nip04_decrypt(secret, peer, text)


class FakeKeycast:
    """respx routes for preload-user (idempotent on vine_id) and the status endpoint."""

    def __init__(self, router: respx.MockRouter, base_url: str = "http://keycast.test"):
        self.kind = "keycast"  # which signer this fake stands for (FakeSigner: "belfry")
        self.users: dict[str, dict[str, Any]] = {}  # vine_id -> user
        self.status: dict[str, str] = {}  # pubkey -> status
        self.preloads = 0
        self.preload_bodies: list[dict[str, Any]] = []
        # derived=True: pubkeys depend on (vine_id, key_version) like Keycast patch 0014
        self.derived = False
        self.status_calls: list[tuple[str, str]] = []
        self.signed: list[dict[str, Any]] = []
        self.keys: dict[str, bytes] = {}  # pubkey -> secret key, for users with a real key
        self.rpc: list[tuple[str, str]] = []  # (method, acting pubkey) of every /api/nostr call
        self.down = False  # /api/nostr answers 503
        base = base_url.rstrip("/")
        self.preload_route = router.post(f"{base}/api/admin/preload-user").mock(
            side_effect=self._preload
        )
        router.post(f"{base}/api/nostr").mock(side_effect=self._sign)
        router.put(
            url__regex=rf"{re.escape(base)}/api/admin/users/(?P<pubkey>[0-9a-f]+)/status"
        ).mock(side_effect=self._set_status)
        # the user API with the last preloaded user's UCAN (the fake hands out one token)
        self.last_pubkey = ""
        self.binds = True  # Keycast patch 0022 (a session bound to its client key)
        self.bunkers: list[
            dict[str, Any]
        ] = []  # {"pubkey", "app_name", "bunker_url", "secret", "bunker_secret"}
        router.post(f"{base}/api/user/profile").mock(side_effect=self._profile)
        router.post(f"{base}/api/user/bunker/create").mock(side_effect=self._bunker)
        router.get(f"{base}/api/user/profile").mock(side_effect=self._get_profile)
        router.get(f"{base}/api/user/sessions").mock(side_effect=self._sessions)
        router.post(f"{base}/api/user/sessions/revoke").mock(side_effect=self._revoke)
        router.get(f"{base}/.well-known/nostr.json").mock(side_effect=self._nip05)

    def _preload(self, request: httpx.Request) -> httpx.Response:
        self.preloads += 1
        body = json.loads(request.content)
        self.preload_bodies.append(body)
        vine_id = body["vine_id"]
        if vine_id not in self.users:
            if any(u["username"].lower() == body["username"].lower() for u in self.users.values()):
                return httpx.Response(
                    409, json={"error": f"User with username {body['username']} already exists"}
                )
            if body.get("pubkey"):
                pubkey = body["pubkey"]
            elif self.derived:
                seed = f"{vine_id}/{body.get('key_version', 0)}".encode()
                pubkey = hashlib.sha256(seed).hexdigest()
            else:
                pubkey = f"{len(self.users) + 1:064x}"
            self.users[vine_id] = {"pubkey": pubkey, "username": body["username"]}
            self.status[pubkey] = "active"
        self.last_pubkey = self.users[vine_id]["pubkey"]
        # a token per user ("ucan-token/<pubkey>"); the bare "ucan-token" some tests pass
        # stands for the user preloaded last
        return httpx.Response(
            200,
            json={
                "pubkey": self.users[vine_id]["pubkey"],
                "token": "ucan-token/" + self.users[vine_id]["pubkey"],
            },
        )

    def _acting(self, request: httpx.Request) -> str:
        """The pubkey of the user a request's UCAN is for."""
        auth = request.headers.get("Authorization") or ""
        if auth.startswith("Bearer ucan-token/"):
            return auth.removeprefix("Bearer ucan-token/")
        return self.last_pubkey

    def _profile(self, request: httpx.Request) -> httpx.Response:
        me = self._acting(request)
        name = json.loads(request.content)["username"].lower()
        for u in self.users.values():
            if u["username"].lower() == name and u["pubkey"] != me:
                return httpx.Response(409, json={"error": "Username is not available."})
        for u in self.users.values():
            if u["pubkey"] == me:
                u["username"] = name
        return httpx.Response(200, json={"success": True})

    def _get_profile(self, request: httpx.Request) -> httpx.Response:
        me = self._acting(request)
        u = next((u for u in self.users.values() if u["pubkey"] == me), None)
        name = u["username"] if u else None
        return httpx.Response(
            200, json={"username": name, "nip05": f"{name}@belfry.test" if name else None}
        )

    def _sessions(self, request: httpx.Request) -> httpx.Response:
        me = self._acting(request)
        rows = [
            {
                "application_name": b["app_name"],
                "redirect_origin": "",
                "bunker_pubkey": PrivateKey(b["bunker_secret"]).public_key_xonly.format().hex(),
                "client_pubkey": b.get("client_pubkey"),
                "created_at": "2026-11-05T00:00:00Z",
                "last_activity": None,
                "activity_count": 0,
            }
            for b in self.bunkers
            if b["pubkey"] == me and not b.get("revoked")
        ]
        return httpx.Response(200, json={"sessions": rows})

    def _revoke(self, request: httpx.Request) -> httpx.Response:
        bp = json.loads(request.content)["bunker_pubkey"]
        for b in self.bunkers:
            if PrivateKey(b["bunker_secret"]).public_key_xonly.format().hex() == bp:
                b["revoked"] = True
        return httpx.Response(200, json={"success": True, "message": "revoked"})

    def _bunker(self, request: httpx.Request) -> httpx.Response:
        from coincurve import PrivateKey

        body = json.loads(request.content)
        # Keycast patch 0022: a connection bound to a client key; one key, one account.
        # ``binds = False`` stands for a signer built without it (the field is ignored).
        client = (body.get("client_pubkey") or "").lower() if self.binds else ""
        me = self._acting(request)
        if client and any(
            b.get("client_pubkey") == client and b["pubkey"] != me for b in self.bunkers
        ):
            return httpx.Response(
                409,
                json={
                    "error": "This client key is already linked to another account.",
                    "code": "client_key_taken",
                },
            )
        key = PrivateKey()
        bunker_pk = key.public_key_xonly.format().hex()
        secret = f"secret-{len(self.bunkers) + 1}"
        url = f"bunker://{bunker_pk}?relay=wss%3A%2F%2Fbunker.belfry.test&secret={secret}"
        self.bunkers.append(
            {
                "pubkey": me,
                "app_name": body["app_name"],
                "bunker_url": url,
                "secret": secret,
                "bunker_secret": key.secret,
                "client_pubkey": client or None,
            }
        )
        return httpx.Response(
            200,
            json={
                "bunker_url": url,
                "bunker_pubkey": bunker_pk,
                "app_name": body["app_name"],
                "origin": None,
                "created_at": "2026-11-05T00:00:00Z",
                **({"client_pubkey": client} if client else {}),
            },
        )

    def _nip05(self, request: httpx.Request) -> httpx.Response:
        name = (request.url.params.get("name") or "").lower()
        names = {u["username"].lower(): u["pubkey"] for u in self.users.values()}
        return httpx.Response(200, json={"names": {name: names[name]} if name in names else {}})

    def _sign(self, request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        auth = request.headers.get("Authorization") or ""
        # one token for the last preloaded user, or "ucan-token/<pubkey>" for a user of
        # ``self.keys`` (tests with real keys: remote apps)
        acting = self.last_pubkey
        if auth.startswith("Bearer ucan-token/"):
            acting = auth.removeprefix("Bearer ucan-token/")
        elif auth != "Bearer ucan-token":
            return httpx.Response(401, json={"error": "unauthorized"})
        self.rpc.append((body["method"], acting))
        if self.down:
            return httpx.Response(503, json={"error": "down"})
        secret = self.keys.get(acting)
        if body["method"] == "get_public_key":
            return httpx.Response(200, json={"result": acting})
        if body["method"] in ("nip44_encrypt", "nip44_decrypt", "nip04_encrypt", "nip04_decrypt"):
            if secret is None:
                return httpx.Response(200, json={"error": "no key for this user in the fake"})
            peer, text = body["params"]
            try:
                out = real_crypt(secret, body["method"], peer, text)
            except Exception as exc:  # noqa: BLE001 — what the signer answers
                return httpx.Response(200, json={"error": f"{body['method']}: {exc}"})
            return httpx.Response(200, json={"result": out})
        if body["method"] != "sign_event":
            return httpx.Response(400, json={"error": f"unsupported {body['method']}"})
        event = dict(body["params"][0])
        if "pubkey" not in event:
            return httpx.Response(400, json={"error": "event must include pubkey"})
        if event["pubkey"] in self.keys:  # a real key: a real signature
            from belfry_onboarding.nip46check import sign_event as real_sign

            event.pop("id", None)
            event.pop("sig", None)
            done = real_sign(self.keys[event["pubkey"]], event)
            self.signed.append(done)
            return httpx.Response(200, json={"result": done})
        event["id"] = f"{len(self.signed) + 1:064x}"
        event["sig"] = "fake-sig"
        self.signed.append(event)
        return httpx.Response(200, json={"result": event})

    def _set_status(self, request: httpx.Request, pubkey: str) -> httpx.Response:
        if pubkey not in self.status:
            return httpx.Response(404, json={"error": "user not found"})
        body = json.loads(request.content)
        if body["status"] in ("suspended", "banned") and not body.get("reason"):
            # Verified 2026-10-23 against Keycast fe9c6460.
            return httpx.Response(
                400, json={"error": "reason is required when status is suspended or banned"}
            )
        self.status[pubkey] = body["status"]
        self.status_calls.append((pubkey, body["status"]))
        return httpx.Response(200, json={"pubkey": pubkey, "status": body["status"]})


class FakeSigner(FakeKeycast):
    """Belfry's own signer (``services/signer``) as respx routes, for ``SignerClient``.

    It keeps the same books as :class:`FakeKeycast` (``users``, ``status``, ``bunkers``,
    ``signed``, ``keys``, ``rpc``, ``preloads``, ``preload_bodies``, ``status_calls``,
    ``down``, ``derived``), so a test written against one runs against the other. Accounts
    are named in the path: ``acct:<vine_id>`` tokens become ``/accounts/<vine_id>``; the
    Keycast fake's literal tokens still work (``ucan-token``: the account preloaded last,
    ``ucan-token/<pubkey>``: the account with that key)."""

    CREATED = 1793836800  # 2026-11-05T00:00:00Z, the Keycast fake's created_at

    def __init__(
        self,
        router: respx.MockRouter,
        base_url: str = "http://signer.test",
        keycast_url: str = "http://keycast.test",
    ):
        super().__init__(router, keycast_url)
        self.kind = "belfry"
        # the signer's "no new accounts" switch (POST /settings; an import closes it)
        self.no_new_accounts = False
        base = re.escape(base_url.rstrip("/"))
        acct = rf"{base}/accounts/(?P<acct>[^/]+)"
        # no named group here: tests swap this route's side effect for one that takes the
        # request alone, as they do with Keycast's preload-user
        self.preload_route = router.put(url__regex=rf"{base}/accounts/[^/]+$").mock(
            side_effect=self._s_put
        )
        router.get(url__regex=rf"{acct}$").mock(side_effect=self._s_get)
        router.put(url__regex=rf"{acct}/username$").mock(side_effect=self._s_username)
        router.post(url__regex=rf"{acct}/sign$").mock(side_effect=self._s_sign)
        router.post(url__regex=rf"{acct}/(?P<op>encrypt|decrypt)$").mock(side_effect=self._s_crypt)
        router.post(url__regex=rf"{acct}/derive$").mock(side_effect=self._s_derive)
        router.post(url__regex=rf"{acct}/connections$").mock(side_effect=self._s_connect)
        router.get(url__regex=rf"{acct}/connections$").mock(side_effect=self._s_connections)
        router.post(url__regex=rf"{acct}/connections/revoke$").mock(side_effect=self._s_revoke)
        router.post(url__regex=rf"{acct}/connections/consent$").mock(side_effect=self._s_consent)
        router.get(url__regex=rf"{base}/settings$").mock(
            side_effect=lambda request: httpx.Response(
                200, json={"no_new_accounts": self.no_new_accounts, "by_environment": False}
            )
        )
        router.get(url__regex=rf"{base}/names/(?P<name>[^/]+)$").mock(side_effect=self._s_name)
        router.post(url__regex=rf"{base}/pubkeys/(?P<pubkey>[^/]+)/status$").mock(
            side_effect=self._s_status
        )

    @staticmethod
    def _err(status: int, code: str) -> httpx.Response:
        return httpx.Response(status, json={"error": code, "message": code})

    def _user(self, acct: str) -> dict[str, Any] | None:
        """The account a path segment names: {"pubkey", "username"?}."""
        from urllib.parse import unquote

        name = unquote(acct)
        if name == "ucan-token":
            pubkey = self.last_pubkey
        elif name.startswith("ucan-token/"):
            pubkey = name.removeprefix("ucan-token/")
        else:
            return self.users.get(name)
        found = next((u for u in self.users.values() if u["pubkey"] == pubkey), None)
        return found or ({"pubkey": pubkey} if pubkey else None)

    def _account_json(self, vine_id: str, u: dict[str, Any]) -> dict[str, Any]:
        return {
            "vine_id": vine_id,
            "pubkey": u["pubkey"],
            "custody": "own" if u.get("own") else "derived",
            "key_version": u.get("key_version", 0),
            "status": "suspended" if self.status.get(u["pubkey"]) != "active" else "active",
            "username": u.get("username"),
        }

    def _s_put(self, request: httpx.Request) -> httpx.Response:
        from urllib.parse import unquote

        self.preloads += 1
        body = json.loads(request.content)
        vine_id = unquote(request.url.raw_path.decode().rsplit("/", 1)[-1])
        # the books show what Keycast's preload-user would have been sent
        self.preload_bodies.append(
            {
                "vine_id": vine_id,
                "username": body.get("username"),
                "key_version": body.get("key_version", 0),
                **({"pubkey": body["own_pubkey"]} if body.get("own_pubkey") else {}),
            }
        )
        own = body.get("own_pubkey")
        u = self.users.get(vine_id)
        if u is None and self.no_new_accounts and not own and not body.get("expect_pubkey"):
            return self._err(409, "no_new_accounts")  # nothing written
        if u is None:
            name = body.get("username")
            if name and any(
                (x.get("username") or "").lower() == name.lower() for x in self.users.values()
            ):
                return self._err(409, "username_taken")
            if own:
                pubkey = own
            elif self.derived:
                seed = f"{vine_id}/{body.get('key_version', 0)}".encode()
                pubkey = hashlib.sha256(seed).hexdigest()
            else:
                pubkey = f"{len(self.users) + 1:064x}"
            want = body.get("expect_pubkey")
            if want and want != pubkey:
                return self._err(409, "mismatch")  # nothing written
            u = {"pubkey": pubkey, "username": name, "own": bool(own)}
            self.users[vine_id] = u
            self.status[pubkey] = "active"
        else:
            for want in (own, body.get("expect_pubkey")):
                if want and want != u["pubkey"]:
                    return self._err(409, "mismatch")
        self.last_pubkey = u["pubkey"]
        return httpx.Response(200, json=self._account_json(vine_id, u))

    def _s_get(self, request: httpx.Request, acct: str) -> httpx.Response:
        u = self._user(acct)
        if u is None:
            return self._err(404, "not_found")
        return httpx.Response(200, json=self._account_json(acct, u))

    def _s_username(self, request: httpx.Request, acct: str) -> httpx.Response:
        u = self._user(acct)
        if u is None:
            return self._err(404, "not_found")
        name = json.loads(request.content)["username"].lower()
        for other in self.users.values():
            if (other.get("username") or "").lower() == name and other["pubkey"] != u["pubkey"]:
                return self._err(409, "username_taken")
        u["username"] = name
        return httpx.Response(200, json=self._account_json(acct, u))

    def _s_name(self, request: httpx.Request, name: str) -> httpx.Response:
        from urllib.parse import unquote

        want = unquote(name).lower()
        for vine_id, u in self.users.items():
            if (u.get("username") or "").lower() == want:
                return httpx.Response(
                    200, json={"name": want, "pubkey": u["pubkey"], "vine_id": vine_id}
                )
        return self._err(404, "not_found")

    def _s_status(self, request: httpx.Request, pubkey: str) -> httpx.Response:
        if pubkey not in self.status:
            return self._err(404, "not_found")
        status = json.loads(request.content)["status"]
        if status not in ("active", "suspended"):
            return self._err(422, "invalid")
        self.status[pubkey] = status
        self.status_calls.append((pubkey, status))
        return httpx.Response(200, json={"updated": 1})

    def _s_derive(self, request: httpx.Request, acct: str) -> httpx.Response:
        import hashlib

        u = self._user(acct)
        if u is None:
            return self._err(404, "not_found")
        purpose = str(json.loads(request.content).get("purpose") or "")
        if not purpose:
            return self._err(422, "invalid")
        self.rpc.append(("derive_secret", u["pubkey"]))
        secret = hashlib.sha256(f"{u['pubkey']}/{purpose}".encode()).hexdigest()
        return httpx.Response(200, json={"secret": secret})

    def _s_sign(self, request: httpx.Request, acct: str) -> httpx.Response:
        u = self._user(acct)
        if u is None:
            return self._err(404, "not_found")
        acting = u["pubkey"]
        self.rpc.append(("sign_event", acting))
        if self.down:
            return httpx.Response(503, json={"error": "down"})
        event = json.loads(request.content).get("event")
        if not isinstance(event, dict):
            return self._err(422, "invalid")
        event = dict(event)
        if event.get("pubkey") and event["pubkey"] != acting:
            return self._err(422, "invalid")
        event["pubkey"] = acting
        if acting in self.keys:  # a real key: a real signature
            from belfry_onboarding.nip46check import sign_event as real_sign

            event.pop("id", None)
            event.pop("sig", None)
            done = real_sign(self.keys[acting], event)
        else:
            done = {**event, "id": f"{len(self.signed) + 1:064x}", "sig": "fake-sig"}
        self.signed.append(done)
        return httpx.Response(200, json={"event": done})

    def _s_crypt(self, request: httpx.Request, acct: str, op: str) -> httpx.Response:
        u = self._user(acct)
        if u is None:
            return self._err(404, "not_found")
        body = json.loads(request.content)
        method = f"{body.get('scheme', 'nip44')}_{op}"
        self.rpc.append((method, u["pubkey"]))
        if self.down:
            return httpx.Response(503, json={"error": "down"})
        secret = self.keys.get(u["pubkey"])
        if secret is None:
            return self._err(422, "invalid")
        try:
            out = real_crypt(secret, method, body["peer"], body["text"])
        except Exception:  # noqa: BLE001 — what the signer answers
            return self._err(422, "invalid")
        return httpx.Response(200, json={"result": out})

    def _s_connect(self, request: httpx.Request, acct: str) -> httpx.Response:
        from coincurve import PrivateKey

        u = self._user(acct)
        if u is None:
            return self._err(404, "not_found")
        body = json.loads(request.content)
        client = (body.get("client_pubkey") or "").lower()
        if client and any(
            b.get("client_pubkey") == client and b["pubkey"] != u["pubkey"] for b in self.bunkers
        ):
            return self._err(409, "client_key_taken")
        key = PrivateKey()
        bunker_pk = key.public_key_xonly.format().hex()
        secret = f"secret-{len(self.bunkers) + 1}"
        url = f"bunker://{bunker_pk}?relay=wss%3A%2F%2Fbunker.belfry.test&secret={secret}"
        self.bunkers.append(
            {
                "pubkey": u["pubkey"],
                "app_name": body["app"],
                "bunker_url": url,
                "secret": secret,
                "bunker_secret": key.secret,
                "client_pubkey": client or None,
                "scope": body.get("scope", "own"),
                "decrypt": body.get("decrypt") is True,
                "origin": str(body.get("origin") or ""),
                "kind": body.get("kind", "nip46"),
            }
        )
        if body.get("scope", "own") not in ("own", "outside") or body.get("kind", "nip46") not in (
            "nip46",
            "http",
        ):
            return self._err(422, "invalid")
        return httpx.Response(
            200,
            json={
                "id": f"{len(self.bunkers):032x}",
                "scope": body.get("scope", "own"),
                "bunker_url": url,
                "bunker_pubkey": bunker_pk,
                "pubkey": u["pubkey"],
                "app": body["app"],
                "kind": body.get("kind", "nip46"),
                "decrypt": body.get("decrypt") is True,
                "origin": str(body.get("origin") or ""),
                "created_at": self.CREATED,
                **({"client_pubkey": client} if client else {"expires_at": self.CREATED + 600}),
            },
        )

    def expire_unclaimed(self) -> int:
        """Ten minutes later (``SIGNER_UNCLAIMED_SECONDS``): a connection made without a client
        key that nobody connected to is gone, as in the signer (store.rs ``expire_unclaimed``);
        one of kind ``http`` (an app's sign-in used over the API) stays."""
        n = 0
        for b in self.bunkers:
            if b.get("kind") == "http":
                continue
            if not b.get("revoked") and not b.get("client_pubkey"):
                b["revoked"] = True
                n += 1
        return n

    def _s_connections(self, request: httpx.Request, acct: str) -> httpx.Response:
        u = self._user(acct)
        if u is None:
            return self._err(404, "not_found")
        rows = [
            {
                "id": f"{i + 1:032x}",
                "app": b["app_name"],
                "label": b["app_name"],
                "bunker_pubkey": PrivateKey(b["bunker_secret"]).public_key_xonly.format().hex(),
                "client_pubkey": b.get("client_pubkey"),
                "derive": [],
                "created_at": self.CREATED,
                "last_used_at": None,
                "uses": 0,
                "expires_at": None,
                "scope": b.get("scope", "own"),
                "decrypt": bool(b.get("decrypt")),
                "origin": b.get("origin", ""),
                "kind": b.get("kind", "nip46"),
                "revoked_at": None,
            }
            for i, b in enumerate(self.bunkers)
            if b["pubkey"] == u["pubkey"] and not b.get("revoked")
        ]
        return httpx.Response(200, json=rows)

    def _s_consent(self, request: httpx.Request, acct: str) -> httpx.Response:
        u = self._user(acct)
        if u is None:
            return self._err(404, "not_found")
        body = json.loads(request.content)
        if not isinstance(body.get("decrypt"), bool):
            return self._err(422, "invalid")
        for b in self.bunkers:
            if (
                b["pubkey"] == u["pubkey"]
                and not b.get("revoked")
                and PrivateKey(b["bunker_secret"]).public_key_xonly.format().hex()
                == body.get("bunker_pubkey")
            ):
                b["decrypt"] = body["decrypt"]
                return httpx.Response(200, json={"decrypt": body["decrypt"]})
        return self._err(404, "not_found")

    def _s_revoke(self, request: httpx.Request, acct: str) -> httpx.Response:
        u = self._user(acct)
        if u is None:
            return self._err(404, "not_found")
        bp = json.loads(request.content).get("bunker_pubkey")
        if not bp:
            return self._err(422, "invalid")
        n = 0
        for b in self.bunkers:
            if (
                b["pubkey"] == u["pubkey"]
                and not b.get("revoked")
                and PrivateKey(b["bunker_secret"]).public_key_xonly.format().hex() == bp
            ):
                b["revoked"] = True
                n += 1
        return httpx.Response(200, json={"revoked": n})


class FakeIssuer:
    """respx stand-in for walt.id Issuer2's offer endpoint: records the credentialData and
    status overrides, answers with an offer URL carrying a pre-authorized code."""

    def __init__(self, router: respx.MockRouter, base_url: str = "http://issuer.test"):
        self.offers: list[dict[str, Any]] = []
        base = base_url.rstrip("/")
        router.post(f"{base}/issuer2/credential-offers").mock(side_effect=self._create)

    def _create(self, request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        self.offers.append(body)
        n = len(self.offers)
        offer = {
            "credential_issuer": "http://localhost:7005/openid4vci",
            "credential_configuration_ids": ["village_pass"],
            "grants": (
                {"authorization_code": {"issuer_state": f"session-{n:03d}"}}
                if body.get("authMethod") == "AUTHORIZED"
                else {
                    "urn:ietf:params:oauth:grant-type:pre-authorized_code": {
                        "pre-authorized_code": f"code-{n:03d}"
                    }
                }
            ),
        }
        from urllib.parse import quote

        return httpx.Response(
            200,
            json={
                "offerId": f"offer-{n:03d}",
                "profileId": body["profileId"],
                "authMethod": body.get("authMethod"),
                "expiresAt": 1_900_000_000_000,
                "credentialOffer": "openid-credential-offer://?credential_offer="
                + quote(json.dumps(offer, separators=(",", ":")), safe=""),
            },
        )


class FakeVerifier:
    """respx stand-in for walt.id Verifier2: sessions are created pending; a test marks one as
    presented (``succeed``) or failed and the info endpoint reflects it."""

    def __init__(self, router: respx.MockRouter, base_url: str = "http://verifier.test"):
        self.sessions: dict[str, dict[str, Any]] = {}
        self.created: list[dict[str, Any]] = []
        base = base_url.rstrip("/")
        router.post(f"{base}/verification-session/create").mock(side_effect=self._create)
        router.get(url__regex=rf"{re.escape(base)}/verification-session/(?P<sid>[^/]+)/info").mock(
            side_effect=self._info
        )

    def _create(self, request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        self.created.append(body)
        sid = f"vs-{len(self.created):03d}"
        self.sessions[sid] = {"id": sid, "status": "ACTIVE", "attempted": False}
        return httpx.Response(
            200,
            json={
                "sessionId": sid,
                "bootstrapAuthorizationRequestUrl": f"openid4vp://authorize?request_uri="
                f"http%3A%2F%2Flocalhost%3A7004%2Fverification-session%2F{sid}%2Frequest",
            },
        )

    def _info(self, request: httpx.Request, sid: str) -> httpx.Response:
        if sid not in self.sessions:
            return httpx.Response(404, json={"error": "not found"})
        return httpx.Response(200, json=self.sessions[sid])

    def succeed(self, sid: str, claims: dict[str, Any], leaf: str = "MIIBfake") -> None:
        """Mark the session as presented; ``leaf`` is the x5c[0] of the issuer JWT (the fixture
        issuer leaf by default, so the door and bridge accept it)."""
        import base64

        header = (
            base64.urlsafe_b64encode(
                json.dumps({"alg": "ES256", "typ": "dc+sd-jwt", "x5c": [leaf, "MIIBca"]}).encode()
            )
            .rstrip(b"=")
            .decode()
        )
        self.sessions[sid].update(
            {
                "status": "SUCCESSFUL",
                "attempted": True,
                "presented_credentials": {
                    "village_pass": [
                        {
                            "type": "vc-sd_jwt",
                            "credentialData": claims,
                            "signed": f"{header}.e30.c2ln",
                        }
                    ]
                },
                "policy_results": {
                    "vc_policies": [{"policy": {"id": "signature"}, "success": True}]
                },
            }
        )

    def fail(self, sid: str, policy: str = "credential-status") -> None:
        self.sessions[sid].update(
            {
                "status": "FAILED",
                "attempted": True,
                "policy_results": {
                    "vc_policies": [
                        {"policy": {"id": "signature"}, "success": True},
                        {"policy": {"id": policy}, "success": False},
                    ]
                },
            }
        )


class FakeRelay:
    """Stands in for RelayPublisher: records published events, optionally demands AUTH or fails."""

    url = "ws://relay.test"

    def __init__(
        self, require_auth: bool = False, fail: bool = False, max_limit: int | None = None
    ):
        self.require_auth = require_auth
        self.fail = fail
        # like rnostr's `max_limit`: at most this many events per filter, newest first
        self.max_limit = max_limit
        self.events: list[dict[str, Any]] = []
        self.auth_events: list[dict[str, Any]] = []

    def publish(self, event: dict[str, Any], sign) -> None:
        if self.fail:
            raise RuntimeError("relay down")
        if self.require_auth:
            auth = sign(
                {
                    "kind": 22242,
                    "created_at": 0,
                    "tags": [["relay", self.url], ["challenge", "c1"]],
                    "content": "",
                }
            )
            assert auth["kind"] == 22242 and auth["pubkey"] == event["pubkey"]
            self.auth_events.append(auth)
        self.events.append(event)

    def query(self, filters: list[dict[str, Any]], sign) -> list[dict[str, Any]]:
        if self.fail:
            raise RuntimeError("relay down")
        out: list[dict[str, Any]] = []
        for f in filters:
            hits = [
                e
                for e in self.events
                if e["kind"] in f.get("kinds", [e["kind"]])
                and e["pubkey"] in f.get("authors", [e["pubkey"]])
                and e["created_at"] <= f.get("until", e["created_at"])
                and e["created_at"] >= f.get("since", e["created_at"])
                and e.get("id") in f.get("ids", [e.get("id")])
                and all(
                    any(t[0] == name[1:] and t[1] in values for t in e["tags"])
                    for name, values in f.items()
                    if name.startswith("#")
                )
            ]
            caps = [n for n in (f.get("limit"), self.max_limit) if n is not None]
            if caps:
                hits = sorted(hits, key=lambda e: e["created_at"], reverse=True)[: min(caps)]
            out += [e for e in hits if e not in out]
        return out


def flash_of(response) -> str:
    """The one-shot message a redirect carries in its flash cookie (msg and err joined), decoded
    without the key: tests only read it. Messages never travel in the URL."""
    import jwt

    from belfry_onboarding import flash

    for header in response.headers.get_list("set-cookie"):
        name, _, rest = header.partition("=")
        if name.strip() == flash.COOKIE:
            token = rest.split(";", 1)[0].strip('"')
            claims = jwt.decode(token, options={"verify_signature": False})
            return f"{claims.get('msg', '')} {claims.get('err', '')}".strip()
    return ""


class FakeSellerOdoo:
    """The seller's Odoo over JSON-2 (salesodoo.py): partners, invoices posted with a number and a
    structured communication, payments, credit notes. ``down``: every call fails as a network
    error; ``refuse``: Odoo answers 422."""

    TAXES = {10: (21.0, True), 11: (21.0, False)}  # id → (rate, price includes it)

    def __init__(self) -> None:
        self.records: dict[str, dict[int, dict[str, Any]]] = {}
        self.calls: list[tuple[str, str]] = []
        self.down = False
        self.refuse = False
        self.batch_fails = False  # reading several invoices at once fails
        self.unreadable: set[int] = set()  # invoices that can't be read
        self.no_pdf = False
        self.refuse_partner_fields: set[str] = set()  # res.partner fields Odoo refuses (422)
        self.refuse_create: set[str] = set()  # models Odoo refuses to create a record of (403)
        self.add("res.company", name="XL Collective")
        self.add("res.country", code="BE", name="Belgium")
        self.add("res.currency", name="EUR")
        self.add("product.product", display_name="Festival ticket", sale_ok=True)

    def add(self, model: str, **vals: Any) -> int:
        table = self.records.setdefault(model, {})
        rid = max(table, default=0) + 1
        table[rid] = {"id": rid, **vals}
        return rid

    def _fail(self, model: str, method: str) -> None:
        self.calls.append((model, method))
        if self.down:
            raise httpx.ConnectError("odoo down")
        if self.refuse:
            raise OdooError(f"{model}.{method}: refused", {"status": 422})

    @staticmethod
    def _ok(rec: dict[str, Any], domain: list[Any]) -> bool:
        for field, op, value in domain:
            v = rec.get(field, False)
            if isinstance(v, list) and v and isinstance(v[0], int):
                v = v[0]
            if op == "=" and v != value:
                return False
            if op == "!=" and v == value:
                return False
            if op == "=ilike" and str(v).lower() != str(value).lower():
                return False
            if op == "in" and v not in value:
                return False
        return True

    def search_read(self, model, domain, fields, limit=None):
        self._fail(model, "search_read")
        rows = [dict(r) for r in self.records.get(model, {}).values() if self._ok(r, domain)]
        return rows[:limit] if limit else rows

    def read_one(self, model, rec_id, fields):
        self._fail(model, "read")
        r = self.records.get(model, {}).get(rec_id)
        return dict(r) if r else None

    def create(self, model, vals, context=None):
        self._fail(model, "create")
        vals = dict(vals)
        if model in self.refuse_create:
            raise OdooError(f"{model}.create: not allowed", {"status": 403})
        if model == "product.product":
            vals.setdefault("display_name", vals.get("name"))
        if model == "res.partner" and self.refuse_partner_fields & set(vals):
            raise OdooError("res.partner.create: the VAT number is not valid", {"status": 422})
        if model == "account.move":
            total = untaxed = 0.0
            for _, _, line in vals.get("invoice_line_ids", []):
                price = line["price_unit"] * line["quantity"] * (1 - line["discount"] / 100)
                taxes = line["tax_ids"][0][2]
                rate, included = self.TAXES[taxes[0]] if taxes else (0.0, True)
                if included:
                    net = round(price / (1 + rate / 100), 2)
                    untaxed, total = untaxed + net, total + round(price, 2)
                else:
                    gross = round(price * (1 + rate / 100), 2)
                    untaxed, total = untaxed + round(price, 2), total + gross
            vals.update(
                state="draft",
                name="/",
                payment_state="not_paid",
                payment_reference=False,
                amount_untaxed=round(untaxed, 2),
                amount_tax=round(total - untaxed, 2),
                amount_total=round(total, 2),
                journal_id=[1, "Customer Invoices"],
                move_type=vals.get("move_type", "out_invoice"),
            )
        if model in (
            "account.payment.register",
            "account.move.reversal",
            "account.move.send.wizard",
        ):
            vals["context"] = context
        return self.add(model, **vals)

    def call(self, model, method, ids=None, context=None, **params):
        self._fail(model, method)
        moves = self.records.setdefault("account.move", {})
        if model == "account.move" and method == "read":
            if self.batch_fails and len(ids) > 1:
                raise httpx.ReadTimeout("too slow")
            if set(ids) & self.unreadable:
                raise OdooError("account.move.read: gone", {"status": 500})
            return [dict(moves[i]) for i in ids if i in moves]
        if model == "account.move" and method == "action_post":
            for i in ids:
                m = moves[i]
                if m["state"] == "draft":
                    n = sum(1 for x in moves.values() if x["name"] != "/") + 1
                    prefix = "RINV" if m.get("move_type") == "out_refund" else "INV"
                    m.update(state="posted", name=f"{prefix}/2026/{n:04d}")
                    if prefix == "INV":
                        m["payment_reference"] = f"+++000/0000/{n:05d}+++"
            return True
        if model == "account.move" and method == "button_cancel":
            for i in ids:
                moves[i]["state"] = "cancel"
            return True
        if model == "account.move" and method == "get_portal_url":
            return f"/my/invoices/{ids[0]}?access_token=t"
        if model == "account.payment.register" and method == "action_create_payments":
            wiz = self.records[model][ids[0]]
            moves[wiz["context"]["active_id"]]["payment_state"] = "paid"
            moves[wiz["context"]["active_id"]]["paid_journal"] = wiz["journal_id"]
            return True
        if model == "account.move.reversal" and method == "refund_moves":
            wiz = self.records[model][ids[0]]
            orig = moves[wiz["context"]["active_id"]]
            rid = self.add(
                "account.move",
                move_type="out_refund",
                reversed_entry_id=orig["id"],
                state="draft",
                name="/",
                payment_state="not_paid",
                amount_total=orig["amount_total"],
            )
            orig["payment_state"] = "reversed"
            return {"res_id": rid}
        if method == "action_send_and_print":
            wiz = self.records[model][ids[0]]
            if not self.no_pdf:
                import base64

                att = self.add("ir.attachment", datas=base64.b64encode(b"%PDF-1.4 fake").decode())
                moves[wiz["context"]["active_id"]]["invoice_pdf_report_id"] = [att, "inv.pdf"]
            return True
        raise AssertionError(f"unexpected {model}.{method}")


class _RegisterMembers:
    """The members of the stewards "group" of a belfry without Authentik: the people flagged
    ``belfry_steward`` in the register, behind the set operations the tests use on the
    Authentik fake's groups."""

    def __init__(self, book: RegisterStewards):
        self.book = book

    def _pks(self) -> set[int]:
        return {self.book.pk_of(p) for p in self.book.people() if p.get("belfry_steward")}

    def add(self, pk: int) -> None:
        self.book.flag(pk, True)

    def discard(self, pk: int) -> None:
        self.book.flag(pk, False)

    def clear(self) -> None:
        for pk in self._pks():
            self.book.flag(pk, False)

    def __iter__(self):
        return iter(self._pks())

    def __len__(self) -> int:
        return len(self._pks())

    def __contains__(self, pk: object) -> bool:
        return pk in self._pks()

    def __eq__(self, other: object) -> bool:
        return self._pks() == other


class _RegisterGroups(dict):
    def __init__(self, book: RegisterStewards):
        super().__init__()
        self.book = book

    def __setitem__(self, name: str, group: dict[str, Any]) -> None:
        if name != "belfry-stewards":
            return super().__setitem__(name, group)
        members = _RegisterMembers(self.book)
        members.clear()
        for pk in group.get("members", ()):
            members.add(pk)
        super().__setitem__(name, {"pk": group.get("pk", "register"), "members": members})


class _RegisterUsers(list):
    def __init__(self, book: RegisterStewards):
        super().__init__()
        self.book = book

    def append(self, user: dict[str, Any]) -> None:
        super().append(user)
        self.book.person(user.get("email") or "", user.get("name") or "")

    def __iter__(self):
        own = list(super().__iter__())
        seen = {u.get("email") for u in own}
        yield from own
        for p in self.book.people():
            if p.get("email") and p["email"] not in seen:
                yield {"pk": self.book.pk_of(p), "email": p["email"], "name": p.get("name")}


class RegisterStewards:
    """What the tests get as ``authentik`` when the suite runs as a belfry WITHOUT Authentik
    (BELFRY_TEST_SIGNER=belfry): no HTTP routes at all (the service must not call Authentik),
    only the handful of handles the tests use to say who is an admin (``users``, ``groups``,
    ``members``), kept in the register's ``belfry_steward`` flag, which is what the service
    itself reads. A user "pk" is a number the tests made up, or 10 000 000 + the person's id."""

    OFFSET = 10_000_000

    def __init__(self, odoo: Any):
        self._odoo = odoo
        self.services: Any = None  # set by the ``services`` fixture: a test may swap its register
        self.users = _RegisterUsers(self)
        self.groups = _RegisterGroups(self)
        self.groups["belfry-stewards"] = {"pk": "register", "members": set()}
        # what a test of Authentik's side would count: always nothing here
        self.user_creates = 0
        self.connection_creates = 0
        self.connections: list[dict[str, Any]] = []
        self.group_calls: list[tuple[str, str, int]] = []
        self.recovery_links: list[tuple[int, str]] = []

    @property
    def odoo(self) -> Any:
        return self.services.odoo if self.services is not None else self._odoo

    def people(self) -> list[dict[str, Any]]:
        return self.odoo.search_read("res.partner", [], ["email", "name", "belfry_steward"])

    def pk_of(self, person: dict[str, Any]) -> int:
        for u in list.__iter__(self.users):
            if u.get("email") and u["email"] == person.get("email"):
                return int(u["pk"])
        return self.OFFSET + int(person["id"])

    def person(self, email: str, name: str = "") -> list[int]:
        if not email:
            return []
        ids = [p["id"] for p in self.people() if (p.get("email") or "").lower() == email.lower()]
        if not ids:
            ids = [self.odoo.create("res.partner", {"name": name or email, "email": email})]
        return ids

    def flag(self, pk: int, steward: bool) -> None:
        from belfry_onboarding import console

        if isinstance(pk, int) and pk >= self.OFFSET:
            ids = [pk - self.OFFSET]
        else:
            email = next(
                (u.get("email") for u in list.__iter__(self.users) if u.get("pk") == pk), ""
            )
            ids = self.person(email or "")
        if ids:
            self.odoo.write("res.partner", ids, {"belfry_steward": steward})
        console._admins["at"] = 0.0

    def members(self, name: str = "belfry-stewards") -> set[int]:
        return set(self.groups[name]["members"]) if name in self.groups else set()


class _Row(dict):
    """A register record as a dict that stays live: reading it reads the register, changing it
    changes the register (a test sets up a state the service's own calls would take longer to
    reach)."""

    def __init__(self, reg: Any, model: str, rec: dict[str, Any]):
        super().__init__(rec)
        self._reg, self._model = reg, model

    def _save(self) -> None:
        with self._reg._lock:
            self._reg._put(self._model, dict(self))

    def _fresh(self) -> None:
        with self._reg._lock:
            rec = self._reg._get(self._model, dict.__getitem__(self, "id"))
        super().update(rec or {})

    def __getitem__(self, key: str) -> Any:
        self._fresh()
        return super().__getitem__(key)

    def get(self, key: str, default: Any = None) -> Any:
        self._fresh()
        return super().get(key, default)

    def __setitem__(self, key: str, value: Any) -> None:
        self._fresh()
        super().__setitem__(key, value)
        self._save()

    def update(self, *args: Any, **kwargs: Any) -> None:
        self._fresh()
        super().update(*args, **kwargs)
        self._save()

    def setdefault(self, key: str, default: Any = None) -> Any:
        if key not in self or self[key] is None:
            self[key] = default
        return self[key]


class _Tables:
    """``reg.tables[model]``: ``{id: record}`` of the register, read when asked."""

    def __init__(self, reg: Any):
        self._reg = reg

    def __getitem__(self, model: str) -> dict[int, _Row]:
        with self._reg._lock:
            return {r["id"]: _Row(self._reg, model, r) for r in self._reg._all(model)}


class TestRegister(Register):
    """The belfry's own register (register.py) with a few handles for tests: ``add`` a record
    as it is, read or change records through ``tables`` / ``get``, the codes it mailed."""

    __test__ = False

    def add(self, model: str, **vals: Any) -> int:
        with self._lock:
            return self._create(model, vals)

    @property
    def tables(self) -> _Tables:
        return _Tables(self)

    def get(self, model: str, rec_id: int) -> _Row:
        return self.tables[model][rec_id]

    @property
    def mailed_codes(self) -> dict[str, str]:
        """The last code mailed to each address (the code itself is kept only as a hash)."""
        from belfry_onboarding import mailer

        out = {}
        for msg in mailer.SENT:
            if m := re.match(r"(\d{6}) is your", msg["Subject"] or ""):
                out[msg["To"]] = m.group(1)
        return out
