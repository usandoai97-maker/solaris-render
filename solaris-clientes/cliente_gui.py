# language: Python 3.9+, file: cliente_gui.py — GUI desktop do cliente Solaris Coin
"""Programa de mesa: carteira por dispositivo, recuperacao por 24 digitos e mercado com QR."""
import hashlib
import json
import math
import re
import secrets
import sys
import threading
import time
from datetime import datetime
from pathlib import Path

import tkinter as tk
from tkinter import messagebox, simpledialog, ttk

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
from src.market import Market  # noqa: E402
from src.wallet import Wallet  # noqa: E402

BG = "#f4f4f4"
CARD = "#ffffff"
CARD2 = "#ffffff"
LINE = "#d0d0d0"
FG = "#202020"
MUTED = "#606060"
GOLD = "#202020"
GREEN = "#1a7a37"
RED = "#a4262c"
BLUE = "#005a9e"

DEVICE_FILE = config.DATA_DIR / "device.json"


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


lock = threading.Lock()
chain = Blockchain(data_dir=config.DATA_DIR / "chain")
market = Market(chain, Wallet(), config.DATA_DIR / "market.json")
chat = Chat(config.DATA_DIR / "chat.json")


# ---------- estado local ----------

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


def load_device() -> dict:
    if not DEVICE_FILE.exists():
        return {}
    return json.loads(DEVICE_FILE.read_text(encoding="utf-8"))


def save_device(data: dict) -> None:
    config.DATA_DIR.mkdir(parents=True, exist_ok=True)
    DEVICE_FILE.write_text(json.dumps(data, indent=2), encoding="utf-8")


def account_for(device: dict) -> dict:
    if not device.get("account_id"):
        return None
    users = load_users()
    entry = users["accounts"].get(device["account_id"])
    if entry is None or device.get("device_id") not in entry.get("devices", []):
        return None
    return entry


def create_account() -> tuple:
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
    return entry, {"account_id": account_id, "device_id": device_id}


def recovery_digest(code: str) -> str:
    return hashlib.sha256(code.encode("utf-8")).hexdigest()


def generate_code(account_id: str) -> str:
    with lock:
        users = load_users()
        entry = users["accounts"][account_id]
        while True:
            code = "".join(secrets.choice("0123456789") for _ in range(config.RECOVERY_DIGITS))
            digest = recovery_digest(code)
            if not any(a.get("recovery_hash") == digest for a in users["accounts"].values()):
                break
        entry["recovery_hash"] = digest
        entry["recovery_created_at"] = int(time.time())
        save_users(users)
    return code


def bind_code(code: str) -> tuple:
    with lock:
        users = load_users()
        digest = recovery_digest(code)
        entry = next(
            (a for a in users["accounts"].values() if a.get("recovery_hash") == digest),
            None,
        )
        if entry is None:
            raise ValueError("Senha nao encontrada")
        device_id = secrets.token_hex(16)
        entry["devices"].append(device_id)
        save_users(users)
    return entry, {"account_id": entry["account_id"], "device_id": device_id}


# ---------- GUI ----------

class ClienteGUI:
    def __init__(self, root: tk.Tk):
        self.root = root
        self.root.title("Solaris Coin — Cliente")
        self.root.geometry("1060x820")
        self.root.minsize(960, 740)
        self.root.configure(bg=BG)

        self.device = load_device()
        self.entry = account_for(self.device)
        if self.entry is None:
            self.entry, self.device = create_account()
            save_device(self.device)
        self.wallet = Wallet(self.entry["private_key"])

        self.busy = False
        self._build_style()
        self._build_ui()
        self.refresh()

    def _build_style(self):
        style = ttk.Style()
        try:
            style.theme_use("vista")
        except tk.TclError:
            style.theme_use("default")
        style.configure("TLabel", font=("Segoe UI", 9))
        style.configure("Card.TLabel", font=("Segoe UI", 9))
        style.configure("Muted.TLabel", foreground=MUTED, font=("Segoe UI", 8))
        style.configure(
            "Balance.TLabel", foreground=GREEN, font=("Consolas", 16, "bold")
        )
        style.configure("Accent.TButton", font=("Segoe UI", 9, "bold"))
        style.configure("Treeview", rowheight=22)

    def _build_ui(self):
        self.root.columnconfigure(0, weight=1)
        self.root.rowconfigure(1, weight=1)
        header = tk.Frame(self.root, bg=BG)
        header.grid(row=0, column=0, sticky="ew", padx=12, pady=(10, 2))
        tk.Label(
            header, text="Solaris Coin — Cliente", bg=BG, fg=FG,
            font=("Segoe UI", 12, "bold"),
        ).pack(side="left")

        main = tk.Frame(self.root, bg=BG)
        main.grid(row=1, column=0, sticky="nsew", padx=18, pady=6)
        main.columnconfigure(0, weight=0, minsize=350)
        main.columnconfigure(1, weight=1)
        main.rowconfigure(0, weight=1)
        left_outer = tk.Frame(main, bg=BG)
        left_outer.grid(row=0, column=0, sticky="nsew", padx=(0, 14))
        canvas = tk.Canvas(left_outer, bg=BG, highlightthickness=0, bd=0)
        scrollbar = ttk.Scrollbar(left_outer, orient="vertical", command=canvas.yview)
        left = tk.Frame(canvas, bg=BG)
        window_id = canvas.create_window((0, 0), window=left, anchor="nw")
        canvas.configure(yscrollcommand=scrollbar.set)
        canvas.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y")
        left.bind(
            "<Configure>",
            lambda event: canvas.configure(scrollregion=canvas.bbox("all")),
        )
        canvas.bind(
            "<Configure>",
            lambda event: canvas.itemconfigure(window_id, width=event.width),
        )
        canvas.bind(
            "<MouseWheel>",
            lambda event: canvas.yview_scroll(-1 * (event.delta // 120), "units"),
        )

        right = tk.Frame(main, bg=BG)
        right.grid(row=0, column=1, sticky="nsew")

        self._build_wallet(left)
        self._build_recovery(left)
        self._build_buy(left)

        notebook = ttk.Notebook(right)
        notebook.pack(fill="both", expand=True)
        offers_tab = ttk.Frame(notebook)
        trades_tab = ttk.Frame(notebook)
        orders_tab = ttk.Frame(notebook)
        notebook.add(offers_tab, text="Ofertas")
        notebook.add(trades_tab, text="Trocas")
        notebook.add(orders_tab, text="Compras")
        self._build_offers(offers_tab)
        self._build_trades(trades_tab)
        self._build_orders(orders_tab)

        bottom = tk.Frame(self.root, bg=CARD, height=40)
        bottom.grid(row=2, column=0, sticky="ew", padx=18, pady=(6, 12))
        self.status_var = tk.StringVar(value="Pronto.")
        self.status_label = tk.Label(
            bottom, textvariable=self.status_var, bg=CARD, fg=MUTED,
            font=("Segoe UI", 9), anchor="w", padx=10,
        )
        self.status_label.pack(fill="x", pady=8)

    def _build_wallet(self, parent):
        card = ttk.LabelFrame(parent, text=" Minha carteira ", padding=14)
        card.pack(fill="x", pady=(0, 10))
        card.columnconfigure(0, weight=1)
        ttk.Label(card, text="SALDO", style="Muted.TLabel").grid(row=0, column=0, sticky="w")
        self.balance_var = tk.StringVar(value="0 SLS")
        ttk.Label(card, textvariable=self.balance_var, style="Balance.TLabel").grid(
            row=1, column=0, columnspan=2, sticky="w", pady=(2, 8)
        )
        ttk.Label(card, text="ENDEREÇO", style="Muted.TLabel").grid(row=2, column=0, sticky="w")
        self.address_var = tk.StringVar(value=self.wallet.address)
        ttk.Entry(card, textvariable=self.address_var, state="readonly").grid(
            row=3, column=0, sticky="ew"
        )
        ttk.Button(card, text="Copiar", command=self._copy_address).grid(
            row=3, column=1, padx=(8, 0)
        )
        self.device_var = tk.StringVar()
        ttk.Label(card, textvariable=self.device_var, style="Muted.TLabel").grid(
            row=4, column=0, columnspan=2, sticky="w", pady=(8, 0)
        )

    def _build_recovery(self, parent):
        card = ttk.LabelFrame(parent, text=" Recuperação ", padding=14)
        card.pack(fill="x", pady=(0, 10))
        card.columnconfigure(0, weight=1)
        self.recovery_status = tk.StringVar(value="Nenhuma senha gerada.")
        ttk.Label(card, textvariable=self.recovery_status, style="Muted.TLabel").grid(
            row=0, column=0, columnspan=2, sticky="w"
        )
        ttk.Button(
            card, text="Gerar senha de 24 dígitos", command=self.do_generate_code
        ).grid(row=1, column=0, columnspan=2, sticky="ew", pady=(8, 0))
        ttk.Label(card, text="Entrar com senha de outro dispositivo", style="Muted.TLabel").grid(
            row=2, column=0, columnspan=2, sticky="w", pady=(10, 0)
        )
        self.code_var = tk.StringVar()
        ttk.Entry(card, textvariable=self.code_var).grid(row=3, column=0, sticky="ew")
        ttk.Button(card, text="Entrar", command=self.do_bind_code).grid(
            row=3, column=1, padx=(8, 0)
        )

    def _build_buy(self, parent):
        card = ttk.LabelFrame(parent, text=" Comprar SLS ", padding=14)
        card.pack(fill="x")
        card.columnconfigure(0, weight=1)
        ttk.Label(card, text="Quantidade (mínimo R$ 0,01)", style="Muted.TLabel").grid(
            row=0, column=0, sticky="w"
        )
        self.qty_var = tk.StringVar()
        ttk.Entry(card, textvariable=self.qty_var).grid(row=1, column=0, sticky="ew")
        self.price_var = tk.StringVar(value="Preço: —")
        ttk.Label(card, textvariable=self.price_var, style="Muted.TLabel").grid(
            row=2, column=0, sticky="w", pady=(6, 0)
        )
        ttk.Button(
            card, text="Gerar cobrança e QR", style="Accent.TButton",
            command=self.do_buy,
        ).grid(row=3, column=0, sticky="ew", pady=(10, 0))

        payment = ttk.LabelFrame(parent, text=" Cartão de crédito ", padding=14)
        payment.pack(fill="x", pady=(10, 0))
        payment.columnconfigure(0, weight=1)

        self.card_number = tk.StringVar()
        self.card_number.trace_add("write", self._format_card)
        self.card_last = tk.StringVar(value="")
        self.card_brand_var = tk.StringVar(value="")
        ttk.Label(payment, text="Número", style="Muted.TLabel").grid(
            row=0, column=0, columnspan=2, sticky="w"
        )
        ttk.Entry(payment, textvariable=self.card_number, show="•").grid(
            row=1, column=0, columnspan=2, sticky="ew"
        )
        ttk.Label(payment, textvariable=self.card_last, style="Muted.TLabel").grid(
            row=2, column=0, sticky="w", pady=(4, 0)
        )
        ttk.Label(payment, textvariable=self.card_brand_var, style="Muted.TLabel").grid(
            row=2, column=1, sticky="e", pady=(4, 0)
        )

        self.card_expiry = tk.StringVar()
        self.card_expiry.trace_add("write", self._format_expiry)
        self.card_cvv = tk.StringVar()
        self.card_cvv.trace_add("write", self._format_cvv)
        ttk.Label(payment, text="Validade", style="Muted.TLabel").grid(
            row=3, column=0, sticky="w", pady=(8, 0)
        )
        ttk.Label(payment, text="CVV", style="Muted.TLabel").grid(
            row=3, column=1, sticky="w", pady=(8, 0)
        )
        ttk.Entry(payment, textvariable=self.card_expiry, width=10).grid(
            row=4, column=0, sticky="w"
        )
        ttk.Entry(payment, textvariable=self.card_cvv, width=6, show="•").grid(
            row=4, column=1, sticky="w", padx=(8, 0)
        )

        self.card_holder = tk.StringVar()
        ttk.Label(payment, text="Nome impresso", style="Muted.TLabel").grid(
            row=5, column=0, columnspan=2, sticky="w", pady=(8, 0)
        )
        ttk.Entry(payment, textvariable=self.card_holder).grid(
            row=6, column=0, columnspan=2, sticky="ew"
        )

        self.card_installments = tk.StringVar(value="1")
        ttk.Label(payment, text="Parcelas", style="Muted.TLabel").grid(
            row=7, column=0, columnspan=2, sticky="w", pady=(8, 0)
        )
        ttk.Combobox(
            payment, textvariable=self.card_installments,
            values=[str(n) for n in range(1, 13)], state="readonly", width=8,
        ).grid(row=8, column=0, columnspan=2, sticky="w")

        ttk.Button(payment, text="Pagar com cartão", command=self.do_buy_card).grid(
            row=9, column=0, columnspan=2, sticky="ew", pady=(10, 0)
        )
        ttk.Label(
            payment, text="Processado pelo Mercado Pago", style="Muted.TLabel"
        ).grid(row=10, column=0, columnspan=2, sticky="w", pady=(6, 0))

    def _build_offers(self, parent):
        parent.columnconfigure(0, weight=1)
        parent.rowconfigure(2, weight=1)
        form = ttk.LabelFrame(parent, text=" Criar oferta ", padding=10)
        form.grid(row=0, column=0, sticky="ew", pady=8)
        form.columnconfigure(1, weight=1)
        ttk.Label(form, text="Chave Pix", style="Muted.TLabel").grid(row=0, column=0, sticky="w")
        self.pix_var = tk.StringVar()
        ttk.Entry(form, textvariable=self.pix_var).grid(row=0, column=1, sticky="ew")
        ttk.Label(form, text="SLS", style="Muted.TLabel").grid(row=1, column=0, sticky="w", pady=(6, 0))
        self.offer_qty = tk.StringVar()
        ttk.Entry(form, textvariable=self.offer_qty).grid(row=1, column=1, sticky="ew", pady=(6, 0))
        self.offer_price = tk.StringVar()
        ttk.Label(form, text="Preço (R$/SLS) — pode ser menor", style="Muted.TLabel").grid(
            row=2, column=0, sticky="w", pady=(6, 0)
        )
        ttk.Entry(form, textvariable=self.offer_price).grid(
            row=2, column=1, sticky="ew", pady=(6, 0)
        )
        ttk.Button(form, text="Criar oferta", command=self.do_offer).grid(
            row=3, column=0, columnspan=2, sticky="ew", pady=(8, 0)
        )

        frame = ttk.LabelFrame(parent, text=" Ofertas abertas ", padding=10)
        frame.grid(row=2, column=0, sticky="nsew")
        frame.columnconfigure(0, weight=1)
        frame.rowconfigure(0, weight=1)
        cols = ("id", "seller", "sls", "price")
        self.offers_tree = ttk.Treeview(frame, columns=cols, show="headings", height=6)
        for col, text, width in zip(cols, ("ID", "Vendedor", "SLS", "R$/SLS"), (120, 130, 80, 90)):
            self.offers_tree.heading(col, text=text)
            self.offers_tree.column(col, width=width, anchor="w")
        self.offers_tree.grid(row=0, column=0, sticky="nsew")
        offers_scroll = ttk.Scrollbar(frame, orient="vertical", command=self.offers_tree.yview)
        offers_scroll.grid(row=0, column=1, sticky="ns")
        self.offers_tree.configure(yscrollcommand=offers_scroll.set)
        ttk.Button(frame, text="Pagar oferta (abrir QR)", command=self.do_accept).grid(
            row=1, column=0, columnspan=2, sticky="ew", pady=(8, 0)
        )

    def _build_trades(self, parent):
        parent.columnconfigure(0, weight=1)
        parent.rowconfigure(0, weight=1)
        frame = ttk.LabelFrame(parent, text=" Minhas trocas ", padding=10)
        frame.grid(row=0, column=0, sticky="nsew", pady=8)
        frame.columnconfigure(0, weight=1)
        frame.rowconfigure(0, weight=1)
        cols = ("id", "buyer", "sls", "total", "liquido", "status")
        self.trades_tree = ttk.Treeview(frame, columns=cols, show="headings", height=8)
        for col, text, width in zip(
            cols, ("ID", "Comprador", "SLS", "Total R$", "Líquido R$", "Status"),
            (120, 120, 80, 95, 95, 120),
        ):
            self.trades_tree.heading(col, text=text)
            self.trades_tree.column(col, width=width, anchor="w")
        self.trades_tree.grid(row=0, column=0, sticky="nsew")
        ttk.Button(
            frame, text="Confirmar pagamento recebido", command=self.do_settle
        ).grid(row=1, column=0, sticky="ew", pady=(8, 0))
        ttk.Button(frame, text="Abrir chat da troca", command=self.do_chat).grid(
            row=2, column=0, sticky="ew", pady=(6, 0)
        )

    def _build_orders(self, parent):
        parent.columnconfigure(0, weight=1)
        parent.rowconfigure(0, weight=1)
        frame = ttk.LabelFrame(parent, text=" Minhas compras ", padding=10)
        frame.grid(row=0, column=0, sticky="nsew", pady=8)
        frame.columnconfigure(0, weight=1)
        frame.rowconfigure(0, weight=1)
        cols = ("id", "sls", "total", "status")
        self.orders_tree = ttk.Treeview(frame, columns=cols, show="headings", height=8)
        for col, text, width in zip(cols, ("ID", "SLS", "Total R$", "Status"), (140, 90, 100, 150)):
            self.orders_tree.heading(col, text=text)
            self.orders_tree.column(col, width=width, anchor="w")
        self.orders_tree.grid(row=0, column=0, sticky="nsew")
        ttk.Button(frame, text="Ver QR da compra selecionada", command=self.do_show_qr).grid(
            row=1, column=0, sticky="ew", pady=(8, 0)
        )

    # ---------- helpers ----------

    def status(self, text: str, error: bool = False):
        self.status_var.set(text)
        self.status_label.configure(foreground=RED if error else GREEN)

    def _fail(self, exc: Exception):
        self.busy = False
        self.status(str(exc), error=True)
        messagebox.showerror("Solaris Coin", str(exc), parent=self.root)

    def run_async(self, work, done):
        def runner():
            try:
                result = work()
            except Exception as exc:
                self.root.after(0, lambda: self._fail(exc))
                return
            self.root.after(0, lambda: done(result))

        threading.Thread(target=runner, daemon=True).start()

    @staticmethod
    def _number(value: str, label: str) -> float:
        try:
            return float(value.strip().replace(",", "."))
        except ValueError:
            raise ValueError(f"{label} inválido")

    def _copy_address(self):
        self.root.clipboard_clear()
        self.root.clipboard_append(self.wallet.address)
        self.status("Endereço copiado.")

    def _format_card(self, *_):
        digits = re.sub(r"\D", "", self.card_number.get())[:19]
        formatted = " ".join(digits[i:i + 4] for i in range(0, len(digits), 4))
        if formatted != self.card_number.get():
            self.card_number.set(formatted)
        self.card_last.set("•••• " + digits[-4:] if len(digits) >= 4 else "")
        self.card_brand_var.set(market.card_brand(digits) if digits else "")

    def _format_expiry(self, *_):
        digits = re.sub(r"\D", "", self.card_expiry.get())[:4]
        formatted = (digits[:2] + "/" + digits[2:]) if len(digits) > 2 else digits
        if formatted != self.card_expiry.get():
            self.card_expiry.set(formatted)

    def _format_cvv(self, *_):
        digits = re.sub(r"\D", "", self.card_cvv.get())[:4]
        if digits != self.card_cvv.get():
            self.card_cvv.set(digits)

    def _card_details(self):
        number = re.sub(r"\D", "", self.card_number.get())
        if not luhn_valid(number):
            raise ValueError("Número do cartão inválido")
        match = re.match(r"(\d{2})/(\d{2})", self.card_expiry.get().strip())
        if not match:
            raise ValueError("Validade no formato MM/AA")
        month = int(match.group(1))
        year = 2000 + int(match.group(2))
        if not 1 <= month <= 12:
            raise ValueError("Mês inválido")
        now = datetime.now()
        if year < now.year or (year == now.year and month < now.month):
            raise ValueError("Cartão vencido")
        cvv = self.card_cvv.get().strip()
        if len(cvv) < 3:
            raise ValueError("CVV inválido")
        holder = self.card_holder.get().strip()
        if len(holder) < 3:
            raise ValueError("Informe o nome impresso")
        installments = int(self.card_installments.get() or "1")
        return number, month, year, cvv, holder, installments

    def show_qr(self, item: dict, title: str):
        import base64
        import io

        import qrcode
        from PIL import Image, ImageTk

        encoded = item.get("qr_code_base64")
        if encoded:
            image = Image.open(io.BytesIO(base64.b64decode(encoded))).convert("RGB")
        else:
            text = item.get("pix_code") or item.get("checkout_url")
            if not text:
                self.status("Sem QR disponível para este pagamento.", error=True)
                return
            image = qrcode.make(text).convert("RGB")
        image = image.resize((300, 300))
        photo = ImageTk.PhotoImage(image)
        payload = item.get("pix_code") or item.get("checkout_url") or ""
        window = tk.Toplevel(self.root)
        window.title(title)
        window.configure(bg=BG)
        window.transient(self.root)
        tk.Label(window, image=photo, bg="#ffffff").pack(padx=16, pady=16)
        tk.Label(
            window, text=payload, bg=BG, fg=BLUE, font=("Segoe UI", 9),
            wraplength=330, anchor="w",
        ).pack(padx=16, pady=(0, 8))
        ttk.Button(
            window, text="Copiar código Pix",
            command=lambda: (self.root.clipboard_clear(), self.root.clipboard_append(payload)),
        ).pack(pady=(0, 14))
        window._qr_photo = photo

    def refresh(self):
        with lock:
            balance = chain.balance(self.wallet.address)
            offers = [o for o in market.offers() if o["status"] == "aberta"]
            trades = [
                t for t in market.trades()
                if t["seller"] == self.wallet.address or t["buyer"] == self.wallet.address
            ]
            orders = [o for o in market.orders() if o["buyer"] == self.wallet.address]
        self.balance_var.set(f"{balance / 100_000_000:.8f} SLS")
        price_text = (
            "Preço: R$ "
            + format(market.current_price(), ".4f").replace(".", ",")
            + f" por SLS — liberado: {market.available_release():,.0f} SLS"
        )
        self.price_var.set(price_text)
        self.device_var.set(f"Dispositivo {self.device.get('device_id', '')[:10]}…")
        self.recovery_status.set(
            "Senha de 24 dígitos gerada."
            if self.entry.get("recovery_created_at")
            else "Nenhuma senha gerada."
        )
        for tree, rows in (
            (self.offers_tree, [
                (o["id"], o["seller"][:12] + "…", o["sls_amount"], o["brl_per_sls"])
                for o in offers
            ]),
            (self.trades_tree, [
                (t["id"], t["buyer"][:12] + "…", t["sls_amount"],
                 t["buyer_total_brl"], t["seller_net_brl"], t["status"])
                for t in trades
            ]),
            (self.orders_tree, [
                (o["id"], o["sls_amount"], o["total_brl"], o["status"])
                for o in orders
            ]),
        ):
            tree.delete(*tree.get_children())
            for row in rows:
                tree.insert("", "end", values=row)

    # ---------- ações ----------

    def do_generate_code(self):
        try:
            code = generate_code(self.entry["account_id"])
        except Exception as exc:
            self._fail(exc)
            return
        window = tk.Toplevel(self.root)
        window.title("Senha de recuperação")
        window.configure(bg=BG)
        ttk.Label(window, text="Guarde estes 24 dígitos:", style="TLabel").pack(
            padx=18, pady=(16, 4)
        )
        value = tk.StringVar(value=code)
        tk.Entry(
            window, textvariable=value, font=("Consolas", 18, "bold"),
            justify="center", bg=CARD2, fg=GOLD, bd=0, width=26,
        ).pack(padx=18, pady=8)
        ttk.Button(
            window, text="Copiar",
            command=lambda: (self.root.clipboard_clear(), self.root.clipboard_append(code)),
        ).pack(pady=(0, 16))
        self.status("Senha de recuperação gerada.")
        self.refresh()

    def do_bind_code(self):
        code = re.sub(r"\D", "", self.code_var.get())
        if len(code) != config.RECOVERY_DIGITS:
            self.status("A senha deve ter 24 dígitos.", error=True)
            return
        try:
            self.entry, self.device = bind_code(code)
            save_device(self.device)
            self.wallet = Wallet(self.entry["private_key"])
        except Exception as exc:
            self._fail(exc)
            return
        self.code_var.set("")
        self.status("Carteira recuperada neste dispositivo.")
        self.refresh()

    def do_buy(self):
        if self.busy:
            return
        try:
            qty = self._number(self.qty_var.get(), "Quantidade")
        except ValueError as exc:
            self.status(str(exc), error=True)
            return
        with lock:
            price = market.current_price()
        minimum = max(1, math.ceil(config.MIN_PURCHASE_BRL / price - 1e-12))
        if qty < minimum:
            self.status(f"Compra mínima: R$ 0,01 ({minimum} SLS).", error=True)
            return
        self.busy = True
        self.status("Criando cobrança…")

        def work():
            with lock:
                return market.create_purchase(self.wallet.address, qty, price)

        def done(order):
            self.busy = False
            self.qty_var.set("")
            if order.get("qr_code_base64") or order.get("pix_code") or order.get("checkout_url"):
                self.show_qr(order, "QR do pagamento")
                self.status(f"Cobrança {order['id']} — QR gerado.")
            else:
                self.status("Sem QR de pagamento — configure o token.", error=True)
            self.refresh()

        self.run_async(work, done)

    def do_buy_card(self):
        if self.busy:
            return
        try:
            qty = self._number(self.qty_var.get(), "Quantidade")
            number, month, year, cvv, holder, installments = self._card_details()
        except ValueError as exc:
            self.status(str(exc), error=True)
            return
        with lock:
            price = market.current_price()
        minimum = max(1, math.ceil(config.MIN_PURCHASE_BRL / price - 1e-12))
        if qty < minimum:
            self.status(f"Compra mínima: R$ 0,01 ({minimum} SLS).", error=True)
            return

        self.busy = True
        self.status("Processando cartão…")

        def work():
            with lock:
                price = market.current_price()
                order = market.create_purchase(
                    self.wallet.address, qty, price, method="card"
                )
                token = market.create_card_token(
                    number, month, year, cvv, holder
                )
                payment = market.create_card_payment(
                    order["total_brl"],
                    f"{qty} Solaris Coin (SLS)",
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
            return order, payment.get("status")

        def done(result):
            order, status = result
            self.busy = False
            self.qty_var.set("")
            self.card_number.set("")
            self.card_expiry.set("")
            self.card_cvv.set("")
            self.card_holder.set("")
            self.card_installments.set("1")
            self.card_last.set("")
            self.card_brand_var.set("")
            if status in ("approved", "accredited"):
                self.status(f"Cartão aprovado — {order['sls_amount']} SLS creditados.")
            else:
                self.status(f"Pagamento {status or 'pendente'} — aguardando aprovação.", error=True)
            self.refresh()

        self.run_async(work, done)

    def do_offer(self):
        if self.busy:
            return
        try:
            qty = self._number(self.offer_qty.get(), "Quantidade")
            price = (
                self._number(self.offer_price.get(), "Preço")
                if self.offer_price.get().strip()
                else None
            )
        except ValueError as exc:
            self.status(str(exc), error=True)
            return
        pix = self.pix_var.get().strip()
        if not pix or qty <= 0:
            self.status("Pix e quantidade são obrigatórios.", error=True)
            return
        self.busy = True
        self.status("Registrando oferta…")

        def work():
            with lock:
                return market.create_offer(self.wallet, pix, qty, price)

        def done(offer):
            self.busy = False
            self.pix_var.set("")
            self.offer_qty.set("")
            self.offer_price.set("")
            self.status(f"Oferta {offer['id']} criada.")
            self.refresh()

        self.run_async(work, done)

    def do_accept(self):
        if self.busy:
            return
        selected = self.offers_tree.selection()
        if not selected:
            self.status("Selecione uma oferta.", error=True)
            return
        offer_id = self.offers_tree.item(selected[0], "values")[0]
        self.busy = True
        self.status("Reservando oferta…")

        def work():
            with lock:
                return market.accept_offer(offer_id, self.wallet.address)

        def done(trade):
            self.busy = False
            if trade.get("fee_url") and not trade.get("taxa_paga"):
                messagebox.showinfo(
                    "Solaris Coin",
                    f"Pague a taxa de 1% no site antes de liberar os SLS:\n"
                    f"{trade['fee_url']}",
                    parent=self.root,
                )
            if trade.get("pix_code") or trade.get("qr_code_base64"):
                self.show_qr(trade, "QR do pagamento")
                self.status(f"Troca {trade['id']} — QR Pix gerado.")
            else:
                self.status("Sem QR de pagamento.", error=True)
            self.refresh()

        self.run_async(work, done)

    def do_settle(self):
        if self.busy:
            return
        selected = self.trades_tree.selection()
        if not selected:
            self.status("Selecione uma troca.", error=True)
            return
        trade_id = self.trades_tree.item(selected[0], "values")[0]
        trade = next((t for t in market.trades() if t["id"] == trade_id), None)
        if trade is None:
            self.status("Troca nao encontrada.", error=True)
            return
        esperado = float(trade.get("pix_amount_brl", trade["buyer_total_brl"]))
        recebido = simpledialog.askstring(
            "Solaris Coin",
            f"Digite o valor exato recebido no Pix (R$ {esperado:.2f}):",
            parent=self.root,
        )
        if recebido is None:
            return
        try:
            valor = float(recebido.strip().replace(",", "."))
        except ValueError:
            valor = -1.0
        if abs(valor - esperado) > 0.005:
            self.status(f"Valor divergente. Esperado: R$ {esperado:.2f}.", error=True)
            return
        self.busy = True
        self.status("Liquidando troca…")

        def work():
            with lock:
                return market.settle_trade(trade_id, self.wallet)

        def done(trade):
            self.busy = False
            payout = trade.get("pix_payout", {})
            self.status(
                f"Troca concluída — Pix {payout.get('key', '')} recebe "
                f"R$ {payout.get('amount_brl', 0)}."
            )
            self.refresh()

        self.run_async(work, done)

    def do_chat(self):
        selected = self.trades_tree.selection()
        if not selected:
            self.status("Selecione uma troca.", error=True)
            return
        trade_id = self.trades_tree.item(selected[0], "values")[0]
        trade = next((t for t in market.trades() if t["id"] == trade_id), None)
        if trade is None or self.wallet.address not in (
            trade.get("buyer"), trade.get("seller")
        ):
            self.status("Você não participa desta troca.", error=True)
            return

        window = tk.Toplevel(self.root)
        window.title("Chat da troca")
        window.geometry("520x460")
        window.configure(bg=BG)
        status_taxa = "paga" if trade.get("taxa_paga") else "pendente"
        ttk.Label(
            window,
            text=(
                f"Pix: R$ {float(trade.get('pix_amount_brl', trade['buyer_total_brl'])):.2f}"
                f" • taxa 1%: {status_taxa}"
            ),
            style="Muted.TLabel",
        ).pack(anchor="w", padx=12, pady=(10, 0))
        area = tk.Text(window, height=16, bg="#ffffff", fg="#202020", wrap="word")
        area.pack(fill="both", expand=True, padx=12, pady=12)
        area.configure(state="disabled")
        entrada = tk.StringVar()
        ttk.Entry(window, textvariable=entrada).pack(fill="x", padx=12)

        def renderizar():
            with lock:
                mensagens = chat.messages(trade_id)
            area.configure(state="normal")
            area.delete("1.0", "end")
            for mensagem in mensagens:
                quem = (
                    "Você"
                    if mensagem.get("from") == self.wallet.address
                    else "Outro"
                )
                area.insert("end", f"{quem}: {mensagem.get('text', '')}\n")
            area.configure(state="disabled")

        def enviar():
            texto = entrada.get().strip()
            if not texto:
                return
            try:
                with lock:
                    chat.add(trade_id, self.wallet.address, texto)
            except ValueError as exc:
                self.status(str(exc), error=True)
                return
            entrada.set("")
            renderizar()

        ttk.Button(window, text="Enviar", command=enviar).pack(
            fill="x", padx=12, pady=(8, 12)
        )

        def atualizar():
            if window.winfo_exists():
                renderizar()
                window.after(3000, atualizar)

        renderizar()
        window.after(3000, atualizar)

    def do_show_qr(self):
        selected = self.orders_tree.selection()
        if not selected:
            self.status("Selecione uma compra.", error=True)
            return
        order_id = self.orders_tree.item(selected[0], "values")[0]
        order = next((o for o in market.orders() if o["id"] == order_id), None)
        if not order or not (
            order.get("qr_code_base64") or order.get("pix_code") or order.get("checkout_url")
        ):
            self.status("Sem QR disponível para esta compra.", error=True)
            return
        self.show_qr(order, "QR do pagamento")


def main():
    root = tk.Tk()
    ClienteGUI(root)
    root.mainloop()


if __name__ == "__main__":
    main()
