"""Microsoft Entra app login (device code flow) for Outlook SMTP XOAUTH2.

Outlook.com/Hotmail no longer accepts password-based SMTP (535 5.7.139).  This
module lets the user register a public client app once, signs in through the
Microsoft device code flow and stores the delegated refresh token locally in
``oauth.json`` (mode 600, never returned by the API).  The token is requested
for the Outlook SMTP scope ``https://outlook.office.com/SMTP.Send`` and used
as SASL XOAUTH2 when talking to ``smtp-mail.outlook.com``.

No secret is ever placed in a URL query, an error message or an API response.
The Entra client id is public and kept alongside the tenant in the status view.
"""

from __future__ import annotations

import base64
import json
import re
import stat
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable
from pathlib import Path
from typing import Any

from .config import data_home

_AUTH = "https://login.microsoftonline.com"
_SCOPE = "offline_access openid profile https://outlook.office.com/SMTP.Send"
_UUID_RE = re.compile(
    r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$"
)
_TENANT_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9.-]{0,252}$")

_PENDING: dict[str, Any] = {}

RequestFn = Callable[..., tuple[int, dict[str, Any]]]


class OAuthError(RuntimeError):
    """Microsoft OAuth problem with a message safe to show (no secrets)."""


def _oauth_file(home: Path | str | None = None) -> Path:
    return Path(home or data_home()) / "oauth.json"


def load_oauth(home: Path | str | None = None) -> dict[str, Any] | None:
    """Read oauth.json only when it is a private JSON object (mode 600)."""
    path = _oauth_file(home)
    if not path.exists() or stat.S_IMODE(path.stat().st_mode) & 0o077:
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def _write_oauth(home: Path, data: dict[str, Any]) -> None:
    path = _oauth_file(home)
    home.mkdir(parents=True, exist_ok=True)
    if path.exists():
        backups = home / "backups"
        backups.mkdir(parents=True, exist_ok=True)
        stamp = time.strftime("%Y%m%dT%H%M%SZ", time.gmtime())
        bak = backups / f"oauth-{stamp}.json"
        counter = 1
        while bak.exists():
            bak = backups / f"oauth-{stamp}-{counter}.json"
            counter += 1
        bak.write_bytes(path.read_bytes())
        bak.chmod(0o600)
    tmp = path.with_name(".oauth.json.tmp")
    tmp.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    tmp.chmod(0o600)
    tmp.replace(path)
    path.chmod(0o600)


def _validate_client_id(client_id: str) -> str:
    client_id = str(client_id or "").strip()
    if not _UUID_RE.fullmatch(client_id):
        raise OAuthError(
            "Client-ID muss eine GUID aus der Entra-App-Übersicht sein "
            "(z. B. 12345678-1234-1234-1234-123456789abc)."
        )
    return client_id


def _validate_tenant(tenant: str | None) -> str:
    tenant = str(tenant or "consumers").strip() or "consumers"
    if not _TENANT_RE.fullmatch(tenant):
        raise OAuthError("Tenant ist ungültig (consumers, common, organizations oder Tenant-ID/Domain).")
    return tenant


def save_oauth_config(home: Path | str | None, *, client_id: str, tenant: str = "consumers") -> dict[str, Any]:
    """Store the public client id/tenant; changing either drops old tokens."""
    home = Path(home or data_home())
    client_id = _validate_client_id(client_id)
    tenant = _validate_tenant(tenant)
    existing = load_oauth(home) or {}
    same_app = (existing.get("client_id") == client_id and existing.get("tenant") == tenant)
    data = dict(existing) if same_app else {}
    data["client_id"] = client_id
    data["tenant"] = tenant
    _write_oauth(home, data)
    return oauth_status(home)


def oauth_status(home: Path | str | None = None) -> dict[str, Any]:
    """Return non-secret OAuth state; tokens and device codes are never included."""
    home = Path(home or data_home())
    path = _oauth_file(home)
    out: dict[str, Any] = {
        "configured": False, "connected": False, "account": "",
        "client_id": "", "tenant": "consumers",
        "detail": "Microsoft-OAuth nicht eingerichtet (oauth.json fehlt).",
    }
    if not path.exists():
        return out
    mode = stat.S_IMODE(path.stat().st_mode)
    if mode & 0o077:
        out["detail"] = f"{path} ist für andere lesbar (Rechte {mode:o}) – bitte chmod 600."
        return out
    data = load_oauth(home)
    if data is None:
        out["detail"] = f"{path} ist unlesbar oder kein JSON-Objekt."
        return out
    client_id = str(data.get("client_id") or "")
    tenant = str(data.get("tenant") or "consumers")
    out.update(
        configured=bool(client_id),
        client_id=client_id,
        tenant=tenant,
        account=str(data.get("account") or ""),
        connected=bool(data.get("refresh_token") or data.get("access_token")),
    )
    if out["connected"]:
        out["detail"] = "Microsoft-OAuth verbunden" + (f" als {out['account']}." if out["account"] else ".")
    elif out["configured"]:
        out["detail"] = "Client-ID gespeichert – noch nicht mit Microsoft angemeldet."
    else:
        out["detail"] = "Client-ID fehlt."
    return out


def disconnect_microsoft(home: Path | str | None = None) -> dict[str, Any]:
    """Forget the stored tokens but keep the public client id/tenant."""
    home = Path(home or data_home())
    data = load_oauth(home)
    _PENDING.clear()
    if data is not None:
        for key in ("access_token", "refresh_token", "expires_at", "account", "scope", "updated_at"):
            data.pop(key, None)
        _write_oauth(home, data)
    return oauth_status(home)


def _http_request(url: str, *, data: bytes, headers: dict[str, str], timeout: int = 30) -> tuple[int, dict[str, Any]]:
    """POST bytes and return (status, JSON body). HTTP errors are returned, not raised."""
    req = urllib.request.Request(url, data=data, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            status = int(getattr(resp, "status", 200))
            raw = resp.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as exc:
        status = int(exc.code)
        raw = exc.read().decode("utf-8", "replace")
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise OAuthError(f"Microsoft nicht erreichbar ({type(exc).__name__}: {str(exc)[:120]})") from exc
    try:
        body = json.loads(raw) if raw.strip() else {}
    except ValueError:
        body = {"raw": raw[:500]}
    return status, body if isinstance(body, dict) else {"raw": str(body)[:500]}


def _post_form(url: str, fields: dict[str, str], request: RequestFn | None = None) -> tuple[int, dict[str, Any]]:
    body = urllib.parse.urlencode(fields).encode("utf-8")
    headers = {"Content-Type": "application/x-www-form-urlencoded", "Accept": "application/json"}
    return (request or _http_request)(url, data=body, headers=headers)


def _provider_error(status: int, data: dict[str, Any]) -> str:
    code = str(data.get("error") or "").strip()
    desc = data.get("error_description")
    if isinstance(desc, dict):
        desc = desc.get("message")
    text = " ".join(str(desc or "").split())[:220]
    if code and text:
        return f"Microsoft-Fehler {code} (HTTP {status}): {text}"
    if code:
        return f"Microsoft-Fehler {code} (HTTP {status})."
    return f"Microsoft-Anmeldung fehlgeschlagen (HTTP {status})."


def _jwt_claims(token: str) -> dict[str, Any]:
    parts = str(token or "").split(".")
    if len(parts) < 2:
        return {}
    try:
        raw = base64.urlsafe_b64decode(parts[1] + "=" * (-len(parts[1]) % 4))
        claims = json.loads(raw.decode("utf-8", "replace"))
    except (ValueError, OSError):
        return {}
    return claims if isinstance(claims, dict) else {}


def _account_from_token(data: dict[str, Any], fallback: str = "") -> str:
    claims = _jwt_claims(str(data.get("id_token") or ""))
    for key in ("preferred_username", "upn", "email", "unique_name"):
        value = str(claims.get(key) or "").strip()
        if value and "@" in value:
            return value
    return fallback


def _remember_tokens(home: Path, data: dict[str, Any], current: dict[str, Any]) -> dict[str, Any]:
    out = dict(current)
    if data.get("access_token"):
        out["access_token"] = str(data["access_token"])
    if data.get("refresh_token"):
        out["refresh_token"] = str(data["refresh_token"])
    try:
        expires_in = int(data.get("expires_in") or 3600)
    except (TypeError, ValueError):
        expires_in = 3600
    out["expires_at"] = int(time.time()) + max(60, expires_in)
    out["scope"] = str(data.get("scope") or _SCOPE)
    out["account"] = _account_from_token(data, str(out.get("account") or ""))
    out["updated_at"] = int(time.time())
    _write_oauth(home, out)
    return out


def start_device_login(home: Path | str | None, *, client_id: str,
                       tenant: str = "consumers", request: RequestFn | None = None) -> dict[str, Any]:
    """Start the Microsoft device code flow and return only the user-facing code data."""
    home = Path(home or data_home())
    saved = save_oauth_config(home, client_id=client_id, tenant=tenant)
    client_id = str(saved["client_id"])
    tenant = str(saved["tenant"])
    url = f"{_AUTH}/{tenant}/oauth2/v2.0/devicecode"
    status, body = _post_form(url, {"client_id": client_id, "scope": _SCOPE}, request)
    if status != 200 or not body.get("device_code") or not body.get("user_code"):
        raise OAuthError(_provider_error(status, body))
    try:
        expires_in = int(body.get("expires_in") or 900)
        interval = int(body.get("interval") or 5)
    except (TypeError, ValueError):
        expires_in, interval = 900, 5
    _PENDING.clear()
    _PENDING.update({
        "device_code": str(body["device_code"]), "client_id": client_id, "tenant": tenant,
        "expires_at": time.time() + expires_in, "interval": max(1, interval),
    })
    return {
        "pending": True,
        "user_code": str(body.get("user_code") or ""),
        "verification_uri": str(body.get("verification_uri") or "https://microsoft.com/devicelogin"),
        "expires_in": expires_in, "interval": max(1, interval),
        "message": str(body.get("message") or ""),
    }


def poll_device_login(home: Path | str | None = None, request: RequestFn | None = None) -> dict[str, Any]:
    """Poll once; return pending state or the connected (token-free) status."""
    home = Path(home or data_home())
    pending = dict(_PENDING)
    if not pending.get("device_code"):
        raise OAuthError("Keine laufende Microsoft-Anmeldung – bitte neu starten.")
    if time.time() > float(pending.get("expires_at") or 0):
        _PENDING.clear()
        raise OAuthError("Microsoft-Anmeldecode abgelaufen – bitte neu starten.")
    url = f"{_AUTH}/{pending['tenant']}/oauth2/v2.0/token"
    status, body = _post_form(url, {
        "grant_type": "urn:ietf:params:oauth:grant-type:device_code",
        "client_id": str(pending["client_id"]),
        "device_code": str(pending["device_code"]),
    }, request)
    if status == 200 and body.get("access_token"):
        existing = load_oauth(home) or {}
        current = dict(existing, client_id=str(pending["client_id"]), tenant=str(pending["tenant"]))
        _remember_tokens(home, body, current)
        _PENDING.clear()
        result = oauth_status(home)
        result.update({"pending": False})
        return result
    err = str(body.get("error") or "")
    if err == "authorization_pending":
        return {"pending": True, "status": err, "interval": int(pending.get("interval") or 5)}
    if err == "slow_down":
        _PENDING["interval"] = int(pending.get("interval") or 5) + 5
        return {"pending": True, "status": err, "interval": _PENDING["interval"]}
    if err in ("expired_token", "bad_verification_code", "access_denied", "authorization_declined"):
        _PENDING.clear()
        messages = {
            "expired_token": "Microsoft-Anmeldecode abgelaufen – bitte neu starten.",
            "access_denied": "Microsoft-Anmeldung wurde abgebrochen.",
            "authorization_declined": "Microsoft-Anmeldung wurde abgebrochen.",
            "bad_verification_code": "Microsoft-Anmeldecode ungültig – bitte neu starten.",
        }
        raise OAuthError(messages.get(err, _provider_error(status, body)))
    _PENDING.clear()
    raise OAuthError(_provider_error(status, body))


def _refresh_tokens(home: Path, data: dict[str, Any], request: RequestFn | None) -> str:
    url = f"{_AUTH}/{data['tenant']}/oauth2/v2.0/token"
    status, body = _post_form(url, {
        "grant_type": "refresh_token",
        "client_id": str(data["client_id"]),
        "refresh_token": str(data["refresh_token"]),
        "scope": _SCOPE,
    }, request)
    if status == 200 and body.get("access_token"):
        _remember_tokens(home, body, data)
        return str(body["access_token"])
    if str(body.get("error") or "") in ("invalid_grant", "interaction_required", "consent_required"):
        cleaned = dict(data)
        for key in ("access_token", "refresh_token", "expires_at", "account", "scope", "updated_at"):
            cleaned.pop(key, None)
        _write_oauth(home, cleaned)
        raise OAuthError("Microsoft-Anmeldung abgelaufen – bitte erneut anmelden.")
    raise OAuthError(_provider_error(status, body))


def ensure_access_token(home: Path | str | None = None, *, request: RequestFn | None = None,
                        force_refresh: bool = False) -> str:
    """Return a valid Graph access token, refreshing it silently when needed."""
    home = Path(home or data_home())
    data = load_oauth(home)
    if data is None or not data.get("client_id"):
        raise OAuthError("Microsoft-OAuth nicht eingerichtet (Client-ID fehlt oder oauth.json nicht privat).")
    if not force_refresh and data.get("access_token"):
        try:
            expires_at = float(data.get("expires_at") or 0)
        except (TypeError, ValueError):
            expires_at = 0
        if expires_at > time.time() + 120:
            return str(data["access_token"])
    if not data.get("refresh_token"):
        raise OAuthError("Microsoft noch nicht angemeldet – bitte im Entwürfe-Tab anmelden.")
    return _refresh_tokens(home, data, request)


