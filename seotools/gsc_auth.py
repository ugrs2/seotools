"""Google Search Console OAuth (masaüstü uygulaması akışı, PKCE).

Kimlik bilgileri şu sırayla aranır:
  1. Ortam değişkenleri: GSC_CLIENT_ID, GSC_CLIENT_SECRET, GSC_REFRESH_TOKEN
  2. ~/.config/seotools/client_secret.json  (Google Cloud'dan indirilen OAuth istemci dosyası)
     ~/.config/seotools/gsc_token.json      (giriş sonrası kaydedilen refresh token)

Giriş iki şekilde yapılabilir:
  * Yerel: `python -m seotools gsc-giris` → tarayıcı açılır, 127.0.0.1:8765'e dönüş otomatik yakalanır.
  * Uzak sunucu: `gsc-giris --baslat` bir URL verir; onaydan sonra tarayıcının gittiği
    (açılmayan) http://127.0.0.1:8765/?code=... adresi `gsc-giris --bitir '<adres>'` ile verilir.
"""
from __future__ import annotations

import base64
import hashlib
import http.server
import json
import os
import secrets
import threading
import time
import webbrowser
from pathlib import Path
from urllib.parse import parse_qs, urlencode, urlsplit

import requests

from .config import USER_CONFIG_DIR

SCOPE = "https://www.googleapis.com/auth/webmasters.readonly"
AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
PORT = int(os.environ.get("GSC_OAUTH_PORT", "8765"))
REDIRECT_URI = f"http://127.0.0.1:{PORT}/"

CLIENT_FILE = USER_CONFIG_DIR / "client_secret.json"
TOKEN_FILE = USER_CONFIG_DIR / "gsc_token.json"
PENDING_FILE = USER_CONFIG_DIR / "oauth_pending.json"


class AuthMissing(RuntimeError):
    pass


def _write_private(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=1), encoding="utf-8")
    try:
        os.chmod(path, 0o600)  # Windows'ta etkisiz; dosya kullanıcı profilinin ACL'siyle korunur
    except OSError:
        pass


def load_client(client_json: str | None = None) -> tuple[str, str]:
    if client_json:
        src = Path(client_json).expanduser()
        data = json.loads(src.read_text(encoding="utf-8"))
        _write_private(CLIENT_FILE, data)
    if os.environ.get("GSC_CLIENT_ID") and os.environ.get("GSC_CLIENT_SECRET"):
        return os.environ["GSC_CLIENT_ID"], os.environ["GSC_CLIENT_SECRET"]
    if CLIENT_FILE.exists():
        data = json.loads(CLIENT_FILE.read_text(encoding="utf-8"))
        inner = data.get("installed") or data.get("web") or data
        return inner["client_id"], inner["client_secret"]
    raise AuthMissing(
        "OAuth istemcisi bulunamadı. GSC_CLIENT_ID/GSC_CLIENT_SECRET ortam değişkenlerini tanımlayın "
        f"ya da `gsc-giris --istemci client_secret.json` ile dosyayı verin ({CLIENT_FILE})."
    )


def load_refresh_token() -> str:
    if os.environ.get("GSC_REFRESH_TOKEN"):
        return os.environ["GSC_REFRESH_TOKEN"]
    if TOKEN_FILE.exists():
        return json.loads(TOKEN_FILE.read_text(encoding="utf-8"))["refresh_token"]
    raise AuthMissing("GSC girişi yapılmamış. `python -m seotools gsc-giris` çalıştırın (README → GSC bağlantısı).")


def is_configured() -> bool:
    try:
        load_client()
        load_refresh_token()
        return True
    except AuthMissing:
        return False


_cache: dict[str, float | str] = {}


def access_token() -> str:
    if _cache.get("token") and float(_cache.get("exp", 0)) - 60 > time.time():
        return str(_cache["token"])
    cid, csec = load_client()
    r = requests.post(TOKEN_URL, data={
        "client_id": cid, "client_secret": csec,
        "refresh_token": load_refresh_token(), "grant_type": "refresh_token",
    }, timeout=30)
    if r.status_code != 200:
        raise AuthMissing(
            f"Token yenilenemedi ({r.status_code}): {r.text[:300]}\n"
            "OAuth onay ekranı 'Testing' durumundaysa refresh token 7 günde geçersiz olur; "
            "yeniden `gsc-giris` yapın veya uygulamayı 'In production'/'Internal' yapın."
        )
    data = r.json()
    _cache["token"] = data["access_token"]
    _cache["exp"] = time.time() + int(data.get("expires_in", 3600))
    return data["access_token"]


# --- Giriş akışı -------------------------------------------------------------

def _pkce() -> tuple[str, str]:
    verifier = secrets.token_urlsafe(64)[:96]
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    return verifier, challenge


def start_login(client_json: str | None = None) -> str:
    cid, _ = load_client(client_json)
    verifier, challenge = _pkce()
    state = secrets.token_urlsafe(16)
    _write_private(PENDING_FILE, {"verifier": verifier, "state": state, "created": time.time()})
    return AUTH_URL + "?" + urlencode({
        "client_id": cid, "redirect_uri": REDIRECT_URI, "response_type": "code", "scope": SCOPE,
        "access_type": "offline", "prompt": "consent", "state": state,
        "code_challenge": challenge, "code_challenge_method": "S256",
    })


def finish_login(redirected_url: str) -> Path:
    if not PENDING_FILE.exists():
        raise SystemExit("Bekleyen giriş yok; önce `gsc-giris --baslat` çalıştırın.")
    pending = json.loads(PENDING_FILE.read_text(encoding="utf-8"))
    q = parse_qs(urlsplit(redirected_url.strip()).query)
    if "error" in q:
        raise SystemExit(f"Google girişi reddetti: {q['error'][0]}")
    if q.get("state", [""])[0] != pending["state"]:
        raise SystemExit("State eşleşmedi; giriş adresi bu oturuma ait değil. `--baslat` ile yeniden başlayın.")
    code = q.get("code", [""])[0]
    if not code:
        raise SystemExit("Adreste `code` parametresi yok.")
    cid, csec = load_client()
    r = requests.post(TOKEN_URL, data={
        "code": code, "client_id": cid, "client_secret": csec, "redirect_uri": REDIRECT_URI,
        "grant_type": "authorization_code", "code_verifier": pending["verifier"],
    }, timeout=30)
    if r.status_code != 200:
        raise SystemExit(f"Kod token'a çevrilemedi ({r.status_code}): {r.text[:300]}")
    data = r.json()
    if "refresh_token" not in data:
        raise SystemExit("Google refresh token döndürmedi. Hesap izinlerinden uygulamayı kaldırıp tekrar deneyin.")
    _write_private(TOKEN_FILE, {"refresh_token": data["refresh_token"], "scope": data.get("scope"), "created": time.time()})
    PENDING_FILE.unlink(missing_ok=True)
    return TOKEN_FILE


class _CallbackServer(http.server.HTTPServer):
    # Windows'ta SO_REUSEADDR başka bir sürecin dinlediği portu paylaştırır (0.0.0.0:PORT açıkken 127.0.0.1:PORT
    # bağlanır, dönüş yanlış sürece gidebilir); kapalıyken bağlanma hata verir ve aşağıdaki mesaj gösterilir.
    allow_reuse_address = os.name != "nt"


def interactive_login(client_json: str | None = None) -> Path:
    """Yerel makinede: tarayıcıyı açar ve dönüşü 127.0.0.1:PORT'ta yakalar."""
    url = start_login(client_json)
    captured: dict[str, str] = {}

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):  # noqa: N802
            captured["url"] = f"http://127.0.0.1:{PORT}{self.path}"
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write("<h2>seotools: GSC girişi alındı, bu sekmeyi kapatabilirsiniz.</h2>".encode())

        def log_message(self, *a):
            pass

    try:
        srv = _CallbackServer(("127.0.0.1", PORT), Handler)
    except OSError as exc:
        raise SystemExit(
            f"127.0.0.1:{PORT} dinlenemedi ({exc}). Port Windows'ta ayrılmış veya kullanımda olabilir "
            "(`netsh interface ipv4 show excludedportrange protocol=tcp`). GSC_OAUTH_PORT ortam değişkeniyle başka "
            "bir port verin (ör. 53682) veya `gsc-giris --baslat` / `--bitir` akışını kullanın.")
    t = threading.Thread(target=srv.handle_request, daemon=True)
    t.start()
    print("Tarayıcıda şu adresi açın (otomatik açılmazsa):\n\n" + url + "\n")
    webbrowser.open(url)
    t.join(timeout=600)
    srv.server_close()
    if "url" not in captured:
        raise SystemExit("10 dakika içinde dönüş gelmedi.")
    return finish_login(captured["url"])
