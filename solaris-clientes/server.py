# language: Python 3.9+, file: server.py — portal cliente por dispositivo com recuperacao por senha de 24 digitos
"""Portal web: cada dispositivo tem uma carteira SLS; senha de 24 digitos recupera em outro aparelho."""
import base64
import hashlib
import hmac
import html
import io
import json
import math
import re
import secrets
import socket
import sys
import threading
import time
import urllib.parse
import webbrowser
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import qrcode
from qrcode.image.svg import SvgPathImage

import config

if config.FROZEN:
    sys.path.insert(0, str(config.ROOT))
    config.DATA_DIR.mkdir(parents=True, exist_ok=True)
    log_file = open(config.DATA_DIR / "portal.log", "a", encoding="utf-8")
    sys.stdout = log_file
    sys.stderr = log_file
else:
    sys.path.insert(0, str(config.CORE_ROOT))

from src.blockchain import Blockchain  # noqa: E402
from src.chat import Chat  # noqa: E402
from src.config import WALLET_FILE  # noqa: E402
from src.market import Market  # noqa: E402
from src.wallet import Wallet  # noqa: E402

# No .exe a cadeia e o mercado vivem em data/ ao lado do executavel.
CSRF_COOKIE = "sls_csrf"
_rate_hits = {}
_rate_lock = threading.Lock()

chain = Blockchain(data_dir=config.DATA_DIR / "chain" if config.FROZEN else None)
treasury = Wallet.load(WALLET_FILE) if WALLET_FILE.exists() else Wallet()
market = Market(
    chain,
    treasury,
    config.DATA_DIR / "market.json" if config.FROZEN else None,
)
lock = threading.Lock()
chat = Chat(config.DATA_DIR / "chat.json")

CSS = """
body{margin:0;background:#0d1117;color:#e6edf3;font-family:'Segoe UI',sans-serif}
.wrap{max-width:1080px;margin:0 auto;padding:28px 20px}
h1{color:#f0b429;margin:0;font-size:28px}
h2{color:#f0b429;font-size:17px;margin:0 0 12px}
.sub{color:#8b949e;margin:6px 0 24px;font-size:13px}
.card{background:#161b22;border:1px solid #30363d;border-radius:12px;padding:20px;margin-bottom:18px}
.grid{display:grid;grid-template-columns:1fr 1fr;gap:18px}
label{display:block;color:#8b949e;font-size:12px;margin:10px 0 4px}
input{width:100%;box-sizing:border-box;background:#1c2330;color:#e6edf3;border:1px solid #30363d;
border-radius:6px;padding:9px;font-size:14px}
button,.btn{display:inline-block;background:#f0b429;color:#1b1400;border:0;border-radius:6px;
padding:10px 16px;font-weight:bold;font-size:13px;text-decoration:none;cursor:pointer;margin-top:12px}
button.alt,.btn.alt{background:#1c2330;color:#e6edf3;border:1px solid #30363d}
table{width:100%;border-collapse:collapse;font-size:12px}
th{color:#f0b429;text-align:left;padding:8px;border-bottom:1px solid #30363d}
td{padding:8px;border-bottom:1px solid #21262d;word-break:break-all}
.msg{background:#1c2330;border-left:3px solid #3fb950;padding:10px 14px;margin-bottom:16px;font-size:13px}
.err{border-left-color:#f85149}
.code{font-family:Consolas,monospace;font-size:26px;letter-spacing:3px;color:#f0b429;
background:#1c2330;padding:16px;border-radius:8px;text-align:center;margin:14px 0}
a{color:#58a6ff}
"""


# ---------- sessao ----------

def sign_session(identity: dict) -> str:
    payload = dict(identity)
    payload["exp"] = int(time.time()) + config.SESSION_DAYS * 86400
    data = base64.urlsafe_b64encode(
        json.dumps(payload, separators=(",", ":")).encode("utf-8")
    ).decode("ascii").rstrip("=")
    signature = hmac.new(
        config.SESSION_SECRET.encode("utf-8"), data.encode("ascii"), hashlib.sha256
    ).hexdigest()
    return data + "." + signature


def read_session(cookie_header: str):
    for part in cookie_header.split(";"):
        key, _, value = part.strip().partition("=")
        if key != config.SESSION_COOKIE:
            continue
        try:
            data, signature = value.rsplit(".", 1)
            expected = hmac.new(
                config.SESSION_SECRET.encode("utf-8"), data.encode("ascii"), hashlib.sha256
            ).hexdigest()
            if not hmac.compare_digest(signature, expected):
                return None
            raw = base64.urlsafe_b64decode(data + "=" * (-len(data) % 4))
            payload = json.loads(raw.decode("utf-8"))
            if payload.get("exp", 0) < time.time():
                return None
            return payload
        except Exception:
            return None
    return None


def device_cookie(identity: dict) -> str:
    return (
        f"{config.SESSION_COOKIE}={sign_session(identity)}; "
        f"HttpOnly; Path=/; Max-Age={config.SESSION_DAYS * 86400}; SameSite=Lax"
    )


# ---------- contas ----------

def load_users() -> dict:
    if not config.USERS_FILE.exists():
        return {"accounts": {}}
    data = json.loads(config.USERS_FILE.read_text(encoding="utf-8"))
    if "accounts" not in data:
        data = {"accounts": {}}
    return data


def save_users(users: dict) -> None:
    config.DATA_DIR.mkdir(parents=True, exist_ok=True)
    tmp = config.USERS_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(users, indent=2, ensure_ascii=False), encoding="utf-8")
    tmp.replace(config.USERS_FILE)


def create_account() -> tuple:
    """Cada dispositivo novo recebe uma carteira diferente."""
    with lock:
        users = load_users()
        wallet = Wallet()
        account_id = secrets.token_hex(16)
        device_id = secrets.token_hex(16)
        entry = {
            "account_id": account_id,
            "address": wallet.address,
            "private_key": format(wallet.private_key, "064x"),
            "devices": [device_id],
            "recovery_hash": None,
            "recovery_created_at": None,
            "created_at": int(time.time()),
        }
        users["accounts"][account_id] = entry
        save_users(users)
    return entry, device_id


def account_from(identity) -> dict:
    if not identity:
        return None
    with lock:
        users = load_users()
    entry = users["accounts"].get(identity.get("account_id"))
    if entry is None or identity.get("device_id") not in entry.get("devices", []):
        return None
    return entry


def wallet_of(entry: dict) -> Wallet:
    return Wallet(entry["private_key"])


def recovery_digest(code: str) -> str:
    return hashlib.sha256(code.encode("utf-8")).hexdigest()


# ---------- html ----------

def esc(value) -> str:
    return html.escape(str(value))


def qr_data_uri(text: str) -> str:
    """QR em SVG embutido na pagina — sem depender de servico externo."""
    code = qrcode.QRCode(border=2, error_correction=qrcode.constants.ERROR_CORRECT_M)
    code.add_data(text)
    code.make(fit=True)
    buffer = io.BytesIO()
    code.make_image(image_factory=SvgPathImage).save(buffer)
    svg = base64.b64encode(buffer.getvalue()).decode("ascii")
    return "data:image/svg+xml;base64," + svg


def payment_page(order: dict) -> str:
    encoded = order.get("qr_code_base64")
    link = order.get("checkout_url")
    pix_code = order.get("pix_code")
    if not (encoded or pix_code or link):
        return page(
            "Pagamento",
            "<div class='card'><h2>Sem QR de pagamento</h2>"
            "<p class='sub'>Este pedido foi criado sem token do Mercado Pago. "
            "Configure o token para gerar o QR code.</p>"
            "<a class='btn alt' href='/app'>Voltar</a></div>",
        )
    image = (
        "data:image/png;base64," + encoded
        if encoded
        else qr_data_uri(pix_code or link)
    )
    payload = pix_code or link or ""
    body = (
        "<div class='card'><h2>QR code do pagamento</h2>"
        f"<p class='sub'>Pedido {esc(order['id'])} — total R$ {esc(order['total_brl'])}</p>"
        f"<div style='text-align:center'><img src='{image}' "
        "alt='QR code' style='width:260px;height:260px;background:#fff;padding:12px;border-radius:8px'></div>"
        f"<p class='sub'>Código Pix: {esc(payload)}</p>"
        "<a class='btn alt' href='/app'>Voltar</a></div>"
    )
    return page("Pagamento", body)


def page(title: str, body: str, message: str = "", error: bool = False) -> str:
    msg_class = "msg err" if error else "msg"
    msg = f'<div class="{msg_class}">{esc(message)}</div>' if message else ""
    return (
        "<!doctype html><html lang='pt-br'><head><meta charset='utf-8'>"
        "<meta name='viewport' content='width=device-width,initial-scale=1'>"
        f"<title>{esc(title)}</title><style>{CSS}</style></head><body>"
        f"<div class='wrap'><h1>◈ Solaris Coin</h1>"
        f"<div class='sub'>Portal do cliente — SLS</div>{msg}{body}</div></body></html>"
    )


def download_page() -> str:
    return page(
        "Instalador — Solaris Coin",
        """<div class="card"><h2>Solaris Coin — Cliente</h2>
        <p class="sub">Baixe o programa, instale no Windows e abra o aplicativo.
        Cada dispositivo recebe uma carteira SLS própria; a senha de 24 dígitos
        recupera a mesma carteira em outro aparelho.</p>
        <a class="btn" href="/download/solaris-cliente.zip">Baixar cliente (.zip com .bat)</a></div>
        <div class="card"><h2>Como usar</h2>
        <p class="sub">1. Baixe e instale. 2. Entre neste dispositivo. 3. Compre SLS com Pix ou cartão.
        4. Venda com Pix direto e converse com o comprador no chat privado da troca.
        5. Guarde a senha de 24 dígitos para trocar de aparelho.</p></div>
        """,
    )


def chat_page(entry: dict, trade: dict, messages: list) -> str:
    eu = entry["address"]
    linhas = "".join(
        "<p class='sub'>"
        f"<b>{'Você' if m.get('from') == eu else 'Outro'}</b> — {esc(m.get('text', ''))}"
        "</p>"
        for m in messages
    ) or "<p class='sub'>Nenhuma mensagem ainda.</p>"
    body = (
        f"<div class='card'><h2>Chat da troca {esc(trade['id'])}</h2>"
        f"<p class='sub'>Pix direto ao vendedor: R$ {float(trade.get('pix_amount_brl', trade['buyer_total_brl'])):.2f}</p>"
        f"<p class='sub'>Taxa 1%: R$ {esc(trade['fee_brl'])} — "
        + ("paga" if trade.get("taxa_paga") else "pendente")
        + "</p>"
        + (
            f"<p class='sub'><a href='{esc(trade['fee_url'])}'>Pagar taxa no site</a></p>"
            if trade.get("fee_url") and not trade.get("taxa_paga") else ""
        )
        + "<p class='sub'>Somente comprador e vendedor veem estas mensagens.</p>"
        f"{linhas}</div>"
        f"<div class='card'><form method='post' action='/chat/{esc(trade['id'])}'>"
        "<label>Mensagem</label><input name='message' maxlength='500' required>"
        "<button type='submit'>Enviar</button></form>"
        f"<a href='/app'>Voltar</a> • "
        f"<a href='/chat/{esc(trade['id'])}'>Atualizar</a></div>"
    )
    return page("Chat — Solaris Coin", body)


def trade_for(entry: dict, trade_id: str):
    return next(
        (
            t for t in market.trades()
            if t["id"] == trade_id
            and entry["address"] in (t.get("buyer"), t.get("seller"))
        ),
        None,
    )


def login_page() -> str:
    return page(
        "Entrar — Solaris Coin",
        """<div class="card"><h2>Entre na sua carteira</h2>
        <p class="sub">Cada dispositivo recebe uma carteira SLS propria, criada na primeira entrada.
        Se trocar ou perder o aparelho, use a senha de 24 digitos para recuperar a mesma carteira.</p>
        <a class="btn" href="/auth/device">Entrar neste dispositivo</a></div>
        <div class="card"><h2>Recuperar em outro dispositivo</h2>
        <form method="post" action="/recovery/login">
          <label>Senha de 24 digitos</label>
          <input name="code" inputmode="numeric" maxlength="24" required>
          <button type="submit">Entrar com a senha</button>
        </form></div>""",
    )


def dashboard(entry: dict, identity: dict, message: str = "") -> str:
    with lock:
        balance = chain.balance(entry["address"])
        offers = [o for o in market.offers() if o["status"] == "aberta"]
        trades = [
            t for t in market.trades()
            if t["seller"] == entry["address"] or t["buyer"] == entry["address"]
        ]
        orders = [o for o in market.orders() if o["buyer"] == entry["address"]]
        price = market.current_price()

    offer_rows = "".join(
        f"<tr><td>{esc(o['id'])}</td><td>{esc(o['seller'][:14])}…</td>"
        f"<td>{esc(o['sls_amount'])}</td><td>R$ {esc(o['brl_per_sls'])}</td>"
        f"<td><form method='post' action='/accept'>"
        f"<input type='hidden' name='offer_id' value='{esc(o['id'])}'>"
        f"<button type='submit'>Comprar</button></form></td></tr>"
        for o in offers
    ) or "<tr><td colspan='5'>Nenhuma oferta aberta.</td></tr>"

    trade_rows = "".join(
        f"<tr><td>{esc(t['id'])}</td><td>{esc(t['buyer'][:12])}…</td>"
        f"<td>{esc(t['sls_amount'])}</td><td>R$ {esc(t['buyer_total_brl'])}</td>"
        f"<td>R$ {esc(t['seller_net_brl'])}</td>"
        f"<td>{esc(t['status'])}</td>"
        f"<td><a href='/chat/{esc(t['id'])}'>Chat</a> "
        + (
            f"<a href='{esc(t['fee_url'])}'>Pagar taxa 1%</a> "
            if t.get("fee_url") and not t.get("taxa_paga") else ""
        )
        + f"<form method='post' action='/settle'>"
        f"<input type='hidden' name='trade_id' value='{esc(t['id'])}'>"
        f"<input name='confirm_amount' size='9' required "
        f"placeholder='R$ {float(t['buyer_total_brl']):.2f}'>"
        f"<button type='submit'>Confirmar</button></form></td></tr>"
        for t in trades
    ) or "<tr><td colspan='7'>Nenhuma troca.</td></tr>"

    order_rows = "".join(
        f"<tr><td>{esc(o['id'])}</td><td>{esc(o['sls_amount'])}</td>"
        f"<td>R$ {esc(o['total_brl'])}</td><td>{esc(o['status'])}</td>"
        f"<td><form method='post' action='/qr'>"
        f"<input type='hidden' name='order_id' value='{esc(o['id'])}'>"
        f"<button type='submit'>Ver QR</button></form></td></tr>"
        for o in orders
    ) or "<tr><td colspan='5'>Nenhuma compra.</td></tr>"

    recuperacao = (
        f"Senha de 24 digitos gerada em {time.strftime('%d/%m/%Y %H:%M', time.localtime(entry['recovery_created_at']))}."
        if entry.get("recovery_created_at")
        else "Nenhuma senha de recuperacao gerada ainda."
    )

    body = f"""
    <div class="card">
      <div style="display:flex;justify-content:space-between;align-items:center">
        <div><strong>Dispositivo {esc(identity.get('device_id', '')[:8])}</strong>
        <div class="sub">Carteira vinculada a este aparelho</div></div>
        <a class="btn alt" href="/logout">Sair</a>
      </div>
      <p class="sub">Endereco SLS: {esc(entry['address'])}</p>
      <h2>Saldo: {balance / 100_000_000:.8f} SLS</h2>
    </div>
    <div class="card"><h2>Recuperacao da carteira</h2>
      <p class="sub">{esc(recuperacao)} Dispositivos vinculados: {len(entry.get('devices', []))}.</p>
      <form method="post" action="/recovery/generate">
        <button type="submit">Gerar nova senha de 24 digitos</button>
      </form>
      <p class="sub">Guarde estes dígitos. Gerar outra invalida a anterior.</p>
    </div>
    <div class="grid">
      <div class="card"><h2>Comprar SLS</h2>
        <form method="post" action="/buy">
          <label>Quantidade (SLS) — mínimo R$ 0,01</label><input name="amount" min="1" step="1" required>
          <p class="sub">Preco: R$ {format(price, '.4f').replace('.', ',')} por SLS — liberado: {market.available_release():,.0f} SLS</p>
          <button type="submit">Gerar cobranca</button>
        </form>
        <form method="post" action="/buy/card">
          <label>Cartao de credito</label>
          <input name="number" inputmode="numeric" maxlength="19" autocomplete="cc-number" required>
          <label>Validade (MM/AA)</label><input name="expiry" placeholder="MM/AA" maxlength="5" pattern="[0-9]{2}/[0-9]{2}" autocomplete="cc-exp" required>
          <label>CVV</label><input name="cvv" inputmode="numeric" maxlength="4" autocomplete="cc-csc" required>
          <label>Nome impresso</label><input name="holder" autocomplete="cc-name" required>
          <label>Parcelas</label>
          <select name="installments">
            <option value="1">1</option><option value="2">2</option><option value="3">3</option>
            <option value="4">4</option><option value="5">5</option><option value="6">6</option>
            <option value="7">7</option><option value="8">8</option><option value="9">9</option>
            <option value="10">10</option><option value="11">11</option><option value="12">12</option>
          </select>
          <button type="submit">Pagar com cartao</button>
        </form></div>
      <div class="card"><h2>Vender SLS</h2>
        <form method="post" action="/offer">
          <label>Chave Pix</label><input name="pix_key" required>
          <label>Quantidade (SLS)</label><input name="amount" required>
          <label>Preco (R$/SLS) — pode ser menor</label><input name="price" step="0.0001">
          <button type="submit">Criar oferta</button>
        </form></div>
    </div>
    <div class="card"><h2>Ofertas abertas</h2>
      <table><tr><th>ID</th><th>Vendedor</th><th>SLS</th><th>Preco</th><th></th></tr>
      {offer_rows}</table></div>
    <div class="card"><h2>Minhas trocas</h2>
      <table><tr><th>ID</th><th>Comprador</th><th>SLS</th><th>Total</th>
      <th>Liquido</th><th>Status</th><th></th></tr>{trade_rows}</table></div>
    <div class="card"><h2>Minhas compras</h2>
      <table><tr><th>ID</th><th>SLS</th><th>Total</th><th>Status</th><th></th></tr>
      {order_rows}</table></div>
    """
    return page("Minha carteira — Solaris Coin", body, message)


# ---------- seguranca ----------

def csrf_from(cookie_header: str):
    for part in cookie_header.split(";"):
        key, _, value = part.strip().partition("=")
        if key == CSRF_COOKIE and re.fullmatch(r"[a-f0-9]{32}", value):
            return value
    return None


def luhn_valid(number: str) -> bool:
    digits = [int(d) for d in re.sub(r"\D", "", number)]
    if len(digits) < 13:
        return False
    total = 0
    for index, digit in enumerate(reversed(digits)):
        if index % 2 == 1:
            digit *= 2
            if digit > 9:
                digit -= 9
        total += digit
    return total % 10 == 0


def rate_allowed(ip: str, limit: int = 120) -> bool:
    now = time.time()
    with _rate_lock:
        hits = [t for t in _rate_hits.get(ip, []) if now - t < 60]
        if len(hits) >= limit:
            _rate_hits[ip] = hits
            return False
        hits.append(now)
        _rate_hits[ip] = hits
    return True


# ---------- http ----------

class Handler(BaseHTTPRequestHandler):
    server_version = "Solaris/1.0"

    def _ensure_csrf(self):
        token = csrf_from(self.headers.get("Cookie", ""))
        if token:
            return None, token
        token = secrets.token_hex(16)
        cookie = f"{CSRF_COOKIE}={token}; Path=/; SameSite=Lax; Max-Age=86400"
        return cookie, token

    def _send(self, status: int, body: str, content_type: str = "text/html; charset=utf-8",
              cookie: str = None) -> None:
        new_cookie, csrf = self._ensure_csrf()
        if content_type.startswith("text/html") and status == 200:
            body = re.sub(
                r"(<form[^>]*>)",
                lambda match: match.group(1)
                + f'<input type="hidden" name="csrf" value="{csrf}">',
                body,
            )
        if new_cookie:
            cookie = (cookie + "; " + new_cookie) if cookie else new_cookie
        raw = body.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'self'; img-src 'self' data: https://*.mercadopago.com.br; "
            "style-src 'unsafe-inline'; form-action 'self'; frame-ancestors 'none'",
        )
        if cookie:
            self.send_header("Set-Cookie", cookie)
        self.end_headers()
        self.wfile.write(raw)

    def _send_bytes(self, content: bytes, content_type: str, filename: str = None) -> None:
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(content)))
        self.send_header("X-Content-Type-Options", "nosniff")
        if filename:
            self.send_header("Content-Disposition", f'attachment; filename="{filename}"')
        self.end_headers()
        self.wfile.write(content)

    def _redirect(self, location: str, cookie: str = None) -> None:
        self.send_response(302)
        self.send_header("Location", location)
        if cookie:
            self.send_header("Set-Cookie", cookie)
        self.end_headers()

    def _identity(self):
        return read_session(self.headers.get("Cookie", ""))

    def _account(self):
        entry = account_from(self._identity())
        if entry is None:
            self._redirect(
                "/",
                f"{config.SESSION_COOKIE}=; HttpOnly; Path=/; Max-Age=0; SameSite=Lax",
            )
            return None
        return entry

    def _fields(self) -> dict:
        length = int(self.headers.get("Content-Length", 0))
        if length > 16384:
            raise ValueError("corpo da requisicao muito grande")
        raw = self.rfile.read(length).decode("utf-8") if length else ""
        parsed = urllib.parse.parse_qs(raw)
        return {key: values[0].strip() for key, values in parsed.items()}

    def _json_body(self) -> dict:
        length = int(self.headers.get("Content-Length", 0))
        if length > 16384:
            raise ValueError("corpo muito grande")
        raw = self.rfile.read(length).decode("utf-8") if length else "{}"
        return json.loads(raw)

    def do_GET(self):
        path = urllib.parse.urlparse(self.path).path
        query = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
        if not rate_allowed(self.client_address[0]):
            return self._send(429, "Muitas requisicoes.", "text/plain; charset=utf-8")
        try:
            if path == "/health":
                return self._send(200, '{"status":"ok"}', "application/json")
            if re.fullmatch(r"/google[a-z0-9]+\.html", path):
                arquivo = config.ROOT / path.lstrip("/")
                if arquivo.is_file():
                    return self._send_bytes(
                        arquivo.read_bytes(), "text/html; charset=utf-8"
                    )
            if path == "/":
                self._send(200, download_page())
                return
            if path == "/entrar":
                if account_from(self._identity()):
                    self._redirect("/app")
                else:
                    self._send(200, login_page())
                return
            if path.startswith("/download/"):
                filename = path[len("/download/"):]
                if filename != "solaris-cliente.zip":
                    return self._send(404, page("Erro", "<p>Arquivo nao encontrado.</p>"))
                installer = config.ROOT / filename
                if not installer.exists():
                    return self._send(
                        404, page("Erro", "<p>Instalador ainda nao publicado.</p>")
                    )
                return self._send_bytes(
                    installer.read_bytes(),
                    "application/octet-stream",
                    filename,
                )
            if path.startswith("/video/"):
                filename = path[len("/video/"):]
                permitidos = {
                    "solaris-tiktok.mp4",
                    "solaris-tiktok-2.mp4",
                    "solaris-tiktok-3.mp4",
                }
                if filename not in permitidos:
                    return self._send(404, page("Erro", "<p>Video nao encontrado.</p>"))
                arquivo = config.ROOT / "videos" / filename
                if not arquivo.is_file():
                    return self._send(404, page("Erro", "<p>Video nao encontrado.</p>"))
                return self._send_bytes(arquivo.read_bytes(), "video/mp4")
            if path == "/auth/device":
                entry, device_id = create_account()
                identity = {"account_id": entry["account_id"], "device_id": device_id}
                self._redirect("/app", device_cookie(identity))
                return
            if path.startswith("/chat/"):
                entry = self._account()
                if entry is None:
                    return
                trade_id = path[len("/chat/"):]
                trade = trade_for(entry, trade_id)
                if trade is None:
                    return self._send(
                        404, page("Erro", "<p>Troca nao encontrada.</p>")
                    )
                with lock:
                    mensagens = chat.messages(trade_id)
                self._send(200, chat_page(entry, trade, mensagens))
                return
            if path == "/app":
                entry = self._account()
                if entry is None:
                    return
                self._send(200, dashboard(entry, self._identity(), query.get("msg", [""])[0]))
                return
            if path == "/logout":
                self._redirect(
                    "/",
                    f"{config.SESSION_COOKIE}=; HttpOnly; Path=/; Max-Age=0; SameSite=Lax",
                )
                return
            self._send(404, page("Nao encontrado", "<p>Pagina nao encontrada.</p>"))
        except Exception as exc:
            self._send(500, page("Erro", f"<p>{esc(exc)}</p>"))

    def do_POST(self):
        path = urllib.parse.urlparse(self.path).path
        if not rate_allowed(self.client_address[0]):
            return self._send(429, "Muitas requisicoes.", "text/plain; charset=utf-8")
        if path == "/webhook/mercadopago":
            try:
                payload = self._json_body()
                result = process_webhook(payload)
                return self._send(
                    200, json.dumps(result), "application/json; charset=utf-8"
                )
            except Exception as exc:
                return self._send(
                    200,
                    json.dumps({"status": "erro", "detail": str(exc)[:200]}),
                    "application/json; charset=utf-8",
                )
        try:
            fields = self._fields()
        except ValueError as exc:
            return self._send(400, page("Erro", f"<p>{esc(exc)}</p>"))
        expected = csrf_from(self.headers.get("Cookie", ""))
        if not expected or not hmac.compare_digest(fields.get("csrf", ""), expected):
            return self._send(403, page("Erro", "<p>Requisicao invalida.</p>"))

        if path.startswith("/chat/"):
            entry = self._account()
            if entry is None:
                return
            trade_id = path[len("/chat/"):]
            trade = trade_for(entry, trade_id)
            if trade is None:
                return self._send(
                    404, page("Erro", "<p>Troca nao encontrada.</p>")
                )
            try:
                with lock:
                    chat.add(trade_id, entry["address"], fields.get("message", ""))
            except ValueError as exc:
                self._send(400, page("Erro", f"<p>{esc(exc)}</p>"))
                return
            self._redirect("/chat/" + urllib.parse.quote(trade_id))
            return

        if path == "/recovery/login":
            code = re.sub(r"\D", "", fields.get("code", ""))
            if len(code) != config.RECOVERY_DIGITS:
                self._send(
                    400,
                    page("Erro", "<p>A senha deve ter 24 digitos.</p>"),
                    "Senha invalida.",
                    True,
                )
                return
            digest = recovery_digest(code)
            with lock:
                users = load_users()
                entry = next(
                    (a for a in users["accounts"].values() if a.get("recovery_hash") == digest),
                    None,
                )
                if entry is None:
                    self._send(
                        400,
                        page("Erro", "<p>Senha nao encontrada.</p>"),
                        "Senha nao encontrada.",
                        True,
                    )
                    return
                device_id = secrets.token_hex(16)
                entry["devices"].append(device_id)
                save_users(users)
            identity = {"account_id": entry["account_id"], "device_id": device_id}
            self._redirect("/app", device_cookie(identity))
            return

        entry = self._account()
        if entry is None:
            return
        wallet = wallet_of(entry)
        try:
            if path == "/recovery/generate":
                with lock:
                    users = load_users()
                    current = users["accounts"][entry["account_id"]]
                    while True:
                        code = "".join(
                            secrets.choice("0123456789") for _ in range(config.RECOVERY_DIGITS)
                        )
                        digest = recovery_digest(code)
                        if not any(
                            a.get("recovery_hash") == digest
                            for a in users["accounts"].values()
                        ):
                            break
                    current["recovery_hash"] = digest
                    current["recovery_created_at"] = int(time.time())
                    save_users(users)
                body = (
                    "<div class='card'><h2>Guarde esta senha</h2>"
                    f"<div class='code'>{esc(code)}</div>"
                    "<p class='sub'>Digite os 24 digitos em outro dispositivo para entrar "
                    "na mesma carteira. Gerar outra senha invalida esta.</p>"
                    "<a class='btn alt' href='/app'>Voltar</a></div>"
                )
                self._send(200, page("Senha de recuperacao", body))
                return
            if path == "/buy":
                amount = float(fields.get("amount", "0"))
                with lock:
                    price = market.current_price()
                minimum = max(1, math.ceil(config.MIN_PURCHASE_BRL / price - 1e-12))
                if amount < minimum:
                    self._send(
                        400,
                        page(
                            "Erro",
                            f"<p>Quantidade minima: {minimum} SLS.</p>"
                            "<a href='/app'>Voltar</a>",
                            "Quantidade minima nao atingida.",
                            True,
                        ),
                    )
                    return
                with lock:
                    order = market.create_purchase(entry["address"], amount, price)
                self._send(200, payment_page(order))
                return
            if path == "/buy/card":
                amount = float(fields.get("amount", "0"))
                with lock:
                    price = market.current_price()
                minimum = max(1, math.ceil(config.MIN_PURCHASE_BRL / price - 1e-12))
                if amount < minimum:
                    self._send(
                        400,
                        page("Erro", f"<p>Quantidade minima: {minimum} SLS.</p>"),
                        "Quantidade minima nao atingida.",
                        True,
                    )
                    return
                expiry = re.match(r"(\d{2})/(\d{2})", fields.get("expiry", ""))
                number = re.sub(r"\D", "", fields.get("number", ""))
                cvv = re.sub(r"\D", "", fields.get("cvv", ""))
                holder = fields.get("holder", "").strip()
                if not expiry or len(cvv) < 3 or len(holder) < 3 or not luhn_valid(number):
                    self._send(
                        400,
                        page("Erro", "<p>Dados do cartao invalidos.</p>"),
                        "Dados do cartao invalidos.",
                        True,
                    )
                    return
                month = int(expiry.group(1))
                year = 2000 + int(expiry.group(2))
                now = datetime.now()
                if not 1 <= month <= 12 or year < now.year or (
                    year == now.year and month < now.month
                ):
                    self._send(
                        400,
                        page("Erro", "<p>Validade do cartao invalida.</p>"),
                        "Validade do cartao invalida.",
                        True,
                    )
                    return
                installments = int(fields.get("installments", "1") or "1")
                if not 1 <= installments <= 12:
                    installments = 1
                with lock:
                    price = market.current_price()
                    order = market.create_purchase(
                        entry["address"], amount, price, method="card"
                    )
                    token = market.create_card_token(
                        number, month, year, cvv, holder
                    )
                    payment = market.create_card_payment(
                        order["total_brl"],
                        f"{amount} Solaris Coin (SLS)",
                        order["id"],
                        token["id"],
                        market.card_brand(number),
                        installments,
                    )
                    order["payment_id"] = payment.get("id")
                    order["payment_method"] = "card"
                    order["payment_status"] = payment.get("status")
                    if payment.get("status") in ("approved", "accredited"):
                        market.confirm_purchase(order["id"])
                    market._save()
                status = payment.get("status") or "pendente"
                self._send(
                    200,
                    page(
                        "Cartao",
                        f"<div class='card'><h2>Pagamento {esc(status)}</h2>"
                        f"<p class='sub'>Pedido {esc(order['id'])}</p>"
                        "<a class='btn alt' href='/app'>Voltar</a></div>",
                    ),
                )
                return
            if path == "/qr":
                order = next(
                    (
                        o for o in market.orders()
                        if o["id"] == fields.get("order_id", "")
                        and o["buyer"] == entry["address"]
                    ),
                    None,
                )
                if order is None:
                    self._send(
                        400,
                        page("Erro", "<p>Pedido nao encontrado.</p>"),
                        "Pedido nao encontrado.",
                        True,
                    )
                    return
                self._send(200, payment_page(order))
                return
            if path == "/offer":
                with lock:
                    price = fields.get("price", "")
                    offer = market.create_offer(
                        wallet,
                        fields.get("pix_key", ""),
                        float(fields.get("amount", "0")),
                        float(price) if price else None,
                    )
                message = f"Oferta {offer['id']} criada."
            elif path == "/accept":
                with lock:
                    trade = market.accept_offer(fields.get("offer_id", ""), entry["address"])
                message = (
                    f"Troca {trade['id']}: comprador paga R$ {trade['buyer_total_brl']}, "
                    f"vendedor recebe R$ {trade['seller_net_brl']} no Pix."
                )
            elif path == "/settle":
                trade = next(
                    (t for t in market.trades() if t["id"] == fields.get("trade_id", "")),
                    None,
                )
                if trade is None:
                    self._send(400, page("Erro", "<p>Troca nao encontrada.</p>"))
                    return
                try:
                    informado = float(fields.get("confirm_amount", "").replace(",", "."))
                except ValueError:
                    informado = -1.0
                esperado = float(trade.get("pix_amount_brl", trade["buyer_total_brl"]))
                if abs(informado - esperado) > 0.005:
                    self._send(
                        400,
                        page(
                            "Erro",
                            f"<p>Confirme o valor exato recebido: R$ {esperado:.2f}.</p>",
                            "Valor divergente.",
                            True,
                        ),
                    )
                    return
                with lock:
                    trade = market.settle_trade(trade["id"], wallet)
                payout = trade.get("pix_payout", {})
                message = (
                    f"Troca {trade['id']} concluida. Pix {payout.get('key', '')} "
                    f"recebe R$ {payout.get('amount_brl', 0)}."
                )
            else:
                self._send(404, page("Nao encontrado", "<p>Rota nao encontrada.</p>"))
                return
            self._redirect("/app?msg=" + urllib.parse.quote(message))
        except Exception as exc:
            self._send(
                400,
                page("Erro", f"<p>{esc(exc)}</p><a href='/app'>Voltar</a>", str(exc), True),
            )

    def log_message(self, fmt, *args):
        pass


def hourly_price() -> None:
    while True:
        time.sleep(3600)
        with lock:
            market.refresh_price()


class SolarisHTTPServer(ThreadingHTTPServer):
    """Escuta em IPv4 ou IPv6 conforme HOST, aceitando os dois quando possivel."""

    def __init__(self, address, handler):
        self.address_family = (
            socket.AF_INET6 if ":" in address[0] else socket.AF_INET
        )
        super().__init__(address, handler)

    def server_bind(self):
        if self.address_family == socket.AF_INET6:
            self.socket.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_V6ONLY, 0)
        super().server_bind()


def process_webhook(payload: dict) -> dict:
    """Notificacao do Mercado Pago: confirma compras e liquida trocas aprovadas."""
    payment_id = (
        payload.get("data", {}).get("id")
        or payload.get("id")
        or payload.get("payment_id")
    )
    if not payment_id:
        return {"status": "ignored", "reason": "sem payment_id"}
    payment = market.payment_status(payment_id)
    if payment.get("status") not in ("approved", "accredited"):
        return {"status": "pendente", "payment_status": payment.get("status")}
    external = payment.get("external_reference") or ""

    if external.startswith("purchase-"):
        market.confirm_purchase(external, payment_id)
        return {"status": "ok", "tipo": "compra", "id": external}

    if external.startswith("fee-"):
        trade_id = external[len("fee-"):]
        with lock:
            trade = next((t for t in market.trades() if t["id"] == trade_id), None)
            if trade is None or trade["status"] == "concluida":
                return {"status": "ignored", "id": trade_id}
            trade["taxa_paga"] = True
            trade["status"] = "pronto_para_pix"
            trade["fee_payment_id"] = payment_id
            market._save()
        return {"status": "ok", "tipo": "taxa", "id": trade_id}

    if external.startswith("trade-"):
        return {"status": "ignored", "id": external}

    return {"status": "ignored", "external_reference": external}


def main() -> None:
    threading.Thread(target=hourly_price, daemon=True).start()
    server = SolarisHTTPServer((config.HOST, config.PORT), Handler)
    print(f"Portal Solaris Coin em {config.HOST}:{config.PORT}")
    print("Login por dispositivo — cada aparelho tem uma carteira propria")
    print(f"Carteira do tesouro: {treasury.address}")
    try:
        if config.HOST in ("127.0.0.1", "localhost"):
            webbrowser.open(f"http://localhost:{config.PORT}")
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nPortal encerrado.")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
