# language: Python 3.9+, file: src/gui.py — interface desktop da Solaris Coin (tkinter, sem deps)
"""Janela da carteira: saldo, minercao, envio, cadeia e no HTTP em segundo plano."""
import sys
import threading
from pathlib import Path

import tkinter as tk
from tkinter import messagebox, ttk
from http.server import ThreadingHTTPServer

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from src.blockchain import Blockchain  # noqa: E402
from src.config import COIN_UNITS, MIN_FEE, TOTAL_SUPPLY, WALLET_FILE  # noqa: E402
from src.market import Market  # noqa: E402
from src.node import NodeHandler  # noqa: E402
from src.transaction import Transaction  # noqa: E402
from src.wallet import Wallet  # noqa: E402

BG = "#0d1117"
CARD = "#161b22"
CARD2 = "#1c2330"
LINE = "#30363d"
FG = "#e6edf3"
MUTED = "#8b949e"
GOLD = "#f0b429"
GREEN = "#3fb950"
RED = "#f85149"
BLUE = "#58a6ff"


class SolarisGUI:
    def __init__(self, root: tk.Tk):
        self.root = root
        self.root.title("Solaris Coin — Carteira Local")
        self.root.geometry("1020x760")
        self.root.minsize(920, 660)
        self.root.configure(bg=BG)

        self.lock = threading.Lock()
        with self.lock:
            self.chain = Blockchain()
            self.wallet = Wallet.load(WALLET_FILE) if WALLET_FILE.exists() else Wallet()
            if not WALLET_FILE.exists():
                self.wallet.save(WALLET_FILE)
            self.market = Market(self.chain, self.wallet)

        self.node_server = None
        self.busy = False
        self._build_style()
        self._build_ui()
        self.refresh()
        self.root.protocol("WM_DELETE_WINDOW", self._on_close)

    # ---------- estilo ----------

    def _build_style(self):
        style = ttk.Style()
        style.theme_use("clam")
        style.configure("TFrame", background=BG)
        style.configure("Card.TFrame", background=CARD)
        style.configure("TLabel", background=BG, foreground=FG, font=("Segoe UI", 10))
        style.configure(
            "Card.TLabel", background=CARD, foreground=FG, font=("Segoe UI", 10)
        )
        style.configure(
            "Muted.TLabel", background=CARD, foreground=MUTED, font=("Segoe UI", 9)
        )
        style.configure(
            "Title.TLabel",
            background=BG,
            foreground=GOLD,
            font=("Segoe UI", 20, "bold"),
        )
        style.configure(
            "Sub.TLabel", background=BG, foreground=MUTED, font=("Segoe UI", 10)
        )
        style.configure(
            "Balance.TLabel",
            background=CARD,
            foreground=GREEN,
            font=("Consolas", 22, "bold"),
        )
        style.configure(
            "Status.TLabel", background=BG, foreground=MUTED, font=("Segoe UI", 9)
        )
        style.configure(
            "TButton",
            background=CARD2,
            foreground=FG,
            font=("Segoe UI", 10, "bold"),
            borderwidth=1,
            padding=8,
        )
        style.map("TButton", background=[("active", "#2b3444")])
        style.configure(
            "Accent.TButton",
            background=GOLD,
            foreground="#1b1400",
            font=("Segoe UI", 10, "bold"),
            borderwidth=0,
            padding=8,
        )
        style.map("Accent.TButton", background=[("active", "#ffc73d")])
        style.configure(
            "TLabelframe", background=BG, foreground=GOLD, bordercolor=LINE
        )
        style.configure("TLabelframe.Label", background=BG, foreground=GOLD)
        style.configure(
            "TEntry",
            fieldbackground=CARD2,
            foreground=FG,
            insertcolor=FG,
            bordercolor=LINE,
        )
        style.configure(
            "Treeview",
            background=CARD2,
            fieldbackground=CARD2,
            foreground=FG,
            rowheight=26,
            borderwidth=0,
        )
        style.configure(
            "Treeview.Heading",
            background=CARD2,
            foreground=GOLD,
            font=("Segoe UI", 9, "bold"),
        )
        style.map("Treeview", background=[("selected", "#2b3444")])

    # ---------- interface ----------

    def _build_ui(self):
        self.root.columnconfigure(0, weight=1)
        self.root.rowconfigure(1, weight=1)

        header = tk.Frame(self.root, bg=BG, height=78)
        header.grid(row=0, column=0, columnspan=2, sticky="ew", padx=20, pady=(14, 6))
        header.columnconfigure(1, weight=1)
        tk.Label(
            header, text="◈", bg=BG, fg=GOLD, font=("Segoe UI", 30, "bold")
        ).grid(row=0, column=0, rowspan=2, padx=(0, 12))
        tk.Label(
            header, text="SOLARIS COIN", bg=BG, fg=GOLD,
            font=("Segoe UI", 21, "bold"), anchor="w",
        ).grid(row=0, column=1, sticky="w")
        tk.Label(
            header, text="SLS  •  blockchain própria  •  protótipo local, não publicado",
            bg=BG, fg=MUTED, font=("Segoe UI", 9), anchor="w",
        ).grid(row=1, column=1, sticky="w")

        main = tk.Frame(self.root, bg=BG)
        main.grid(row=1, column=0, columnspan=2, sticky="nsew", padx=20, pady=6)
        main.columnconfigure(0, weight=0, minsize=350)
        main.columnconfigure(1, weight=1)
        main.rowconfigure(0, weight=1)

        left = tk.Frame(main, bg=BG)
        left.grid(row=0, column=0, sticky="nsew", padx=(0, 14))
        right = tk.Frame(main, bg=BG)
        right.grid(row=0, column=1, sticky="nsew")

        self._build_wallet_card(left)
        self._build_actions(left)
        self._build_send(left)

        notebook = ttk.Notebook(right)
        notebook.pack(fill="both", expand=True)
        chain_tab = ttk.Frame(notebook)
        market_tab = ttk.Frame(notebook)
        notebook.add(chain_tab, text="Blocos")
        notebook.add(market_tab, text="Mercado")
        self._build_chain(chain_tab)
        self._build_market(market_tab)

        bottom = tk.Frame(self.root, bg=CARD, height=44)
        bottom.grid(row=2, column=0, columnspan=2, sticky="ew", padx=20, pady=(6, 14))
        self.status_var = tk.StringVar(value="Pronto.")
        self.status_label = tk.Label(
            bottom, textvariable=self.status_var, bg=CARD, fg=MUTED,
            font=("Segoe UI", 9), anchor="w", padx=12,
        )
        self.status_label.pack(fill="x", pady=10)
        self.height_var = tk.StringVar(value="Altura: 0")
        tk.Label(
            bottom, textvariable=self.height_var, bg=CARD, fg=GOLD,
            font=("Segoe UI", 9, "bold"),
        ).pack(side="right", padx=12)

    def _build_wallet_card(self, parent):
        card = ttk.LabelFrame(parent, text=" Carteira ", padding=14)
        card.pack(fill="x", pady=(0, 12))
        card.columnconfigure(0, weight=1)

        ttk.Label(card, text="SALDO DISPONÍVEL", style="Muted.TLabel").grid(
            row=0, column=0, sticky="w"
        )
        self.balance_var = tk.StringVar(value="0.00000000 SLS")
        ttk.Label(card, textvariable=self.balance_var, style="Balance.TLabel").grid(
            row=1, column=0, columnspan=2, sticky="w", pady=(2, 2)
        )
        tk.Label(
            card,
            text=f"Suprimento total: {TOTAL_SUPPLY / COIN_UNITS:,.0f} SLS — criado no genesis",
            bg=CARD,
            fg=MUTED,
            font=("Segoe UI", 9),
            anchor="w",
        ).grid(row=2, column=0, columnspan=2, sticky="w", pady=(0, 10))

        ttk.Label(card, text="ENDEREÇO", style="Muted.TLabel").grid(
            row=3, column=0, sticky="w"
        )
        self.address_var = tk.StringVar(value=self.wallet.address)
        address_entry = ttk.Entry(card, textvariable=self.address_var, state="readonly")
        address_entry.grid(row=4, column=0, sticky="ew")
        ttk.Button(card, text="Copiar", command=self._copy_address).grid(
            row=4, column=1, padx=(8, 0)
        )

        ttk.Label(card, text="CHAVE PÚBLICA", style="Muted.TLabel").grid(
            row=5, column=0, sticky="w", pady=(10, 0)
        )
        key_text = self.wallet.public_key_hex
        self.pubkey_var = tk.StringVar(value=key_text[:18] + "…" + key_text[-10:])
        ttk.Label(card, textvariable=self.pubkey_var, style="Muted.TLabel").grid(
            row=6, column=0, columnspan=2, sticky="w"
        )

    def _build_actions(self, parent):
        card = ttk.LabelFrame(parent, text=" Ações ", padding=14)
        card.pack(fill="x", pady=(0, 12))
        ttk.Button(card, text="Atualizar saldo e blocos", command=self.refresh).pack(
            fill="x"
        )

        node_row = tk.Frame(card, bg=CARD)
        node_row.pack(fill="x", pady=(12, 0))
        ttk.Label(node_row, text="Porta do nó", style="Muted.TLabel").pack(side="left")
        self.port_var = tk.StringVar(value="8545")
        ttk.Entry(node_row, textvariable=self.port_var, width=7).pack(side="left", padx=8)
        self.node_btn = ttk.Button(node_row, text="Iniciar nó", command=self.toggle_node)
        self.node_btn.pack(side="left", fill="x", expand=True)
        self.node_state_var = tk.StringVar(value="Nó desligado")
        tk.Label(
            card, textvariable=self.node_state_var, bg=CARD, fg=MUTED,
            font=("Segoe UI", 9), anchor="w",
        ).pack(fill="x", pady=(8, 0))

    def _build_send(self, parent):
        card = ttk.LabelFrame(parent, text=" Enviar SLS ", padding=14)
        card.pack(fill="x")
        card.columnconfigure(1, weight=1)

        ttk.Label(card, text="Destino", style="Muted.TLabel").grid(row=0, column=0, sticky="w")
        self.dest_var = tk.StringVar()
        ttk.Entry(card, textvariable=self.dest_var).grid(row=0, column=1, sticky="ew")

        ttk.Label(card, text="Valor (SLS)", style="Muted.TLabel").grid(
            row=1, column=0, sticky="w", pady=(10, 0)
        )
        self.amount_var = tk.StringVar()
        ttk.Entry(card, textvariable=self.amount_var).grid(
            row=1, column=1, sticky="ew", pady=(10, 0)
        )

        ttk.Button(card, text="Enviar", style="Accent.TButton", command=self.do_send).grid(
            row=2, column=0, columnspan=2, sticky="ew", pady=(10, 0)
        )
        ttk.Label(
            card,
            text="Confirmação automática • sem mineração • suprimento fixo",
            style="Muted.TLabel",
        ).grid(row=3, column=0, columnspan=2, sticky="w", pady=(8, 0))

    def _build_chain(self, parent):
        card = ttk.LabelFrame(parent, text=" Blocos ", padding=12)
        card.pack(fill="both", expand=True)
        card.columnconfigure(0, weight=1)
        card.rowconfigure(0, weight=1)

        columns = ("index", "hash", "txs", "nonce", "difficulty")
        self.tree = ttk.Treeview(card, columns=columns, show="headings", height=12)
        headings = {
            "index": "#",
            "hash": "Hash",
            "txs": "Transações",
            "nonce": "Nonce",
            "difficulty": "Dificuldade",
        }
        widths = {"index": 50, "hash": 320, "txs": 95, "nonce": 110, "difficulty": 95}
        for col in columns:
            self.tree.heading(col, text=headings[col])
            self.tree.column(col, width=widths[col], anchor="w")
        scrollbar = ttk.Scrollbar(card, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=scrollbar.set)
        self.tree.grid(row=0, column=0, sticky="nsew")
        scrollbar.grid(row=0, column=1, sticky="ns")

        self.mempool_var = tk.StringVar(value="Mempool: 0 transações")
        tk.Label(
            card, textvariable=self.mempool_var, bg=CARD, fg=MUTED,
            font=("Segoe UI", 9), anchor="w",
        ).grid(row=1, column=0, columnspan=2, sticky="ew", pady=(10, 0))

        self.tip_var = tk.StringVar(value="Tip: —")
        tk.Label(
            card, textvariable=self.tip_var, bg=CARD, fg=BLUE,
            font=("Consolas", 9), anchor="w",
        ).grid(row=2, column=0, columnspan=2, sticky="ew", pady=(4, 0))

    def _build_market(self, parent):
        parent.columnconfigure(0, weight=1)
        parent.rowconfigure(3, weight=1)

        self.token_var = tk.StringVar(value="Token: não configurado")
        tk.Label(
            parent, textvariable=self.token_var, bg=BG, fg=MUTED,
            font=("Segoe UI", 9), anchor="w",
        ).grid(row=0, column=0, sticky="w", pady=(8, 6))

        buy = ttk.LabelFrame(parent, text=" Comprar SLS ", padding=10)
        buy.grid(row=1, column=0, sticky="ew", pady=(0, 10))
        buy.columnconfigure(1, weight=1)
        ttk.Label(buy, text="Quantidade (SLS)", style="Muted.TLabel").grid(row=0, column=0, sticky="w")
        self.buy_amount = tk.StringVar()
        ttk.Entry(buy, textvariable=self.buy_amount).grid(row=0, column=1, sticky="ew")
        ttk.Label(buy, text="Preço (R$/SLS)", style="Muted.TLabel").grid(row=1, column=0, sticky="w", pady=(6, 0))
        self.buy_price = tk.StringVar()
        ttk.Entry(buy, textvariable=self.buy_price).grid(row=1, column=1, sticky="ew", pady=(6, 0))
        ttk.Button(
            buy, text="Gerar cobrança", style="Accent.TButton",
            command=self.do_purchase,
        ).grid(row=2, column=0, columnspan=2, sticky="ew", pady=(8, 0))

        sell = ttk.LabelFrame(parent, text=" Vender SLS (P2P) ", padding=10)
        sell.grid(row=2, column=0, sticky="ew", pady=(0, 10))
        sell.columnconfigure(1, weight=1)
        ttk.Label(sell, text="Chave Pix", style="Muted.TLabel").grid(row=0, column=0, sticky="w")
        self.sell_pix = tk.StringVar()
        ttk.Entry(sell, textvariable=self.sell_pix).grid(row=0, column=1, sticky="ew")
        ttk.Label(sell, text="Quantidade (SLS)", style="Muted.TLabel").grid(row=1, column=0, sticky="w", pady=(6, 0))
        self.sell_amount = tk.StringVar()
        ttk.Entry(sell, textvariable=self.sell_amount).grid(row=1, column=1, sticky="ew", pady=(6, 0))
        ttk.Label(sell, text="Preço (R$/SLS)", style="Muted.TLabel").grid(row=2, column=0, sticky="w", pady=(6, 0))
        self.sell_price = tk.StringVar()
        ttk.Entry(sell, textvariable=self.sell_price).grid(row=2, column=1, sticky="ew", pady=(6, 0))
        ttk.Button(sell, text="Criar oferta", command=self.do_offer).grid(
            row=3, column=0, columnspan=2, sticky="ew", pady=(8, 0)
        )

        offers = ttk.LabelFrame(parent, text=" Ofertas abertas ", padding=10)
        offers.grid(row=3, column=0, sticky="nsew", pady=(0, 10))
        offers.columnconfigure(0, weight=1)
        offers.rowconfigure(0, weight=1)
        cols = ("id", "seller", "sls", "price")
        self.offers_tree = ttk.Treeview(offers, columns=cols, show="headings", height=4)
        for col, text, width in zip(cols, ("ID", "Vendedor", "SLS", "R$/SLS"), (110, 130, 80, 90)):
            self.offers_tree.heading(col, text=text)
            self.offers_tree.column(col, width=width, anchor="w")
        self.offers_tree.grid(row=0, column=0, sticky="nsew")
        offers_scroll = ttk.Scrollbar(offers, orient="vertical", command=self.offers_tree.yview)
        offers_scroll.grid(row=0, column=1, sticky="ns")
        self.offers_tree.configure(yscrollcommand=offers_scroll.set)
        buyer_row = tk.Frame(offers, bg=CARD)
        buyer_row.grid(row=1, column=0, columnspan=2, sticky="ew", pady=(8, 0))
        ttk.Label(buyer_row, text="Comprador", style="Muted.TLabel").pack(side="left")
        self.buyer_address = tk.StringVar(value=self.wallet.address)
        ttk.Entry(buyer_row, textvariable=self.buyer_address).pack(
            side="left", fill="x", expand=True, padx=8
        )
        ttk.Button(buyer_row, text="Comprar oferta", command=self.do_accept_offer).pack(side="left")

        trades = ttk.LabelFrame(parent, text=" Trocas ", padding=10)
        trades.grid(row=4, column=0, sticky="ew")
        trades.columnconfigure(0, weight=1)
        tcols = ("id", "buyer", "sls", "total", "liquido", "status")
        self.trades_tree = ttk.Treeview(trades, columns=tcols, show="headings", height=4)
        for col, text, width in zip(
            tcols,
            ("ID", "Comprador", "SLS", "Total R$", "Líquido R$", "Status"),
            (105, 115, 70, 85, 85, 110),
        ):
            self.trades_tree.heading(col, text=text)
            self.trades_tree.column(col, width=width, anchor="w")
        self.trades_tree.grid(row=0, column=0, sticky="ew")
        ttk.Button(trades, text="Liquidar troca selecionada", command=self.do_settle_trade).grid(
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

    def _copy_address(self):
        self.root.clipboard_clear()
        self.root.clipboard_append(self.wallet.address)
        self.status("Endereço copiado.")

    def refresh(self):
        with self.lock:
            info = self.chain.info()
            balance = self.chain.balance(self.wallet.address)
            blocks = [block.to_dict() for block in self.chain.chain]
            mempool = len(self.chain.mempool)
            offers = self.market.offers()
            trades = self.market.trades()
            has_token = bool(self.market.token())

        self.balance_var.set(f"{balance / COIN_UNITS:.8f} SLS")
        self.height_var.set(f"Altura: {info['height']}  •  Difficulty: {info['difficulty']}")
        self.mempool_var.set(
            f"Mempool: {mempool} transação(ões)  •  Semana {info['week']}  •  "
            f"próximo release: {info['next_release'] / COIN_UNITS:,.0f} SLS"
        )
        self.tip_var.set("Tip: " + info["tip"])
        self.token_var.set(
            "Token Mercado Livre: configurado"
            if has_token
            else "Token Mercado Livre: não configurado — veja o README"
        )

        self.tree.delete(*self.tree.get_children())
        for block in blocks:
            self.tree.insert(
                "",
                "end",
                values=(
                    block["index"],
                    block["hash"][:24] + "…",
                    len(block["txs"]),
                    block["nonce"],
                    block["difficulty"],
                ),
            )

        self.offers_tree.delete(*self.offers_tree.get_children())
        for offer in offers:
            if offer["status"] != "aberta":
                continue
            self.offers_tree.insert(
                "",
                "end",
                values=(
                    offer["id"],
                    offer["seller"][:12] + "…",
                    offer["sls_amount"],
                    offer["brl_per_sls"],
                ),
            )

        self.trades_tree.delete(*self.trades_tree.get_children())
        for trade in trades:
            self.trades_tree.insert(
                "",
                "end",
                values=(
                    trade["id"],
                    trade["buyer"][:12] + "…",
                    trade["sls_amount"],
                    trade["buyer_total_brl"],
                    trade["seller_net_brl"],
                    trade["status"],
                ),
            )
        self.status(f"Cadeia sincronizada — {info['height'] + 1} blocos.")

    # ---------- ações ----------

    def do_send(self):
        if self.busy:
            return
        address = self.dest_var.get().strip()
        try:
            amount = float(self.amount_var.get().strip().replace(",", "."))
        except ValueError:
            self.status("Valor inválido.", error=True)
            messagebox.showerror("Solaris Coin", "Digite um valor numérico.", parent=self.root)
            return
        if not address or amount <= 0:
            self.status("Destino e valor obrigatórios.", error=True)
            return
        sats = int(round(amount * COIN_UNITS))

        self.busy = True
        self.status("Assinando transação…")

        def work():
            with self.lock:
                utxos = sorted(
                    self.chain.spendable(self.wallet.address),
                    key=lambda entry: entry["amount"],
                )
                chosen, total = [], 0
                for entry in utxos:
                    chosen.append(entry)
                    total += entry["amount"]
                    if total >= sats + MIN_FEE:
                        break
                if total < sats + MIN_FEE:
                    raise ValueError("Saldo insuficiente para enviar essa quantia.")

                inputs = [
                    {
                        "prev_txid": entry["txid"],
                        "prev_index": entry["index"],
                        "pubkey": self.wallet.public_key_hex,
                    }
                    for entry in chosen
                ]
                outputs = [{"address": address, "amount": sats}]
                change = total - sats - MIN_FEE
                if change > 0:
                    outputs.append({"address": self.wallet.address, "amount": change})

                tx = Transaction(inputs, outputs)
                signature = self.wallet.sign(tx.core_bytes())
                for tx_in in tx.inputs:
                    tx_in["signature"] = signature
                self.chain.submit_transaction(tx)

                block, _ = self.chain.mine_block(self.wallet)
            return tx.txid, block

        def done(result):
            txid, block = result
            self.busy = False
            self.dest_var.set("")
            self.amount_var.set("")
            self.status(f"Tx {txid[:16]}… confirmada no bloco #{block.index}.")
            self.refresh()

        self.run_async(work, done)

    # ---------- mercado ----------

    @staticmethod
    def _number(var, label: str) -> float:
        try:
            return float(var.get().strip().replace(",", "."))
        except ValueError:
            raise ValueError(f"{label} inválido")

    def do_purchase(self):
        if self.busy:
            return
        try:
            amount = self._number(self.buy_amount, "Quantidade")
            price = self._number(self.buy_price, "Preço")
            if amount <= 0 or price <= 0:
                raise ValueError("Quantidade e preço devem ser positivos")
        except ValueError as exc:
            self.status(str(exc), error=True)
            return
        self.busy = True
        self.status("Criando cobrança…")

        def work():
            with self.lock:
                return self.market.create_purchase(self.wallet.address, amount, price)

        def done(order):
            self.busy = False
            self.buy_amount.set("")
            self.buy_price.set("")
            if order["checkout_url"]:
                messagebox.showinfo(
                    "Solaris Coin — cobrança",
                    f"Pedido {order['id']}\n"
                    f"Total: R$ {order['total_brl']}\n\n"
                    f"Link: {order['checkout_url']}",
                    parent=self.root,
                )
            self.status(f"Pedido {order['id']} — R$ {order['total_brl']}.")
            self.refresh()

        self.run_async(work, done)

    def do_offer(self):
        if self.busy:
            return
        try:
            amount = self._number(self.sell_amount, "Quantidade")
            price = self._number(self.sell_price, "Preço")
        except ValueError as exc:
            self.status(str(exc), error=True)
            return
        pix = self.sell_pix.get().strip()
        if amount <= 0 or price <= 0 or not pix:
            self.status("Pix, quantidade e preço são obrigatórios.", error=True)
            return
        self.busy = True
        self.status("Registrando oferta…")

        def work():
            with self.lock:
                return self.market.create_offer(self.wallet, pix, amount, price)

        def done(offer):
            self.busy = False
            self.sell_pix.set("")
            self.sell_amount.set("")
            self.sell_price.set("")
            self.status(f"Oferta {offer['id']} aberta — {offer['sls_amount']} SLS.")
            self.refresh()

        self.run_async(work, done)

    def do_accept_offer(self):
        if self.busy:
            return
        selected = self.offers_tree.selection()
        if not selected:
            self.status("Selecione uma oferta.", error=True)
            return
        offer_id = self.offers_tree.item(selected[0], "values")[0]
        buyer = self.buyer_address.get().strip()
        if not buyer:
            self.status("Informe o endereço do comprador.", error=True)
            return
        self.busy = True
        self.status("Reservando oferta…")

        def work():
            with self.lock:
                return self.market.accept_offer(offer_id, buyer)

        def done(trade):
            self.busy = False
            if trade["checkout_url"]:
                messagebox.showinfo(
                    "Solaris Coin — troca P2P",
                    f"Troca {trade['id']}\n"
                    f"Comprador paga: R$ {trade['buyer_total_brl']}\n"
                    f"Vendedor recebe no Pix: R$ {trade['seller_net_brl']}\n\n"
                    f"Link: {trade['checkout_url']}",
                    parent=self.root,
                )
            self.status(
                f"Troca {trade['id']} — comprador R$ {trade['buyer_total_brl']}, "
                f"vendedor R$ {trade['seller_net_brl']} no Pix."
            )
            self.refresh()

        self.run_async(work, done)

    def do_settle_trade(self):
        if self.busy:
            return
        selected = self.trades_tree.selection()
        if not selected:
            self.status("Selecione uma troca.", error=True)
            return
        trade_id = self.trades_tree.item(selected[0], "values")[0]
        self.busy = True
        self.status("Liquidando troca…")

        def work():
            with self.lock:
                return self.market.settle_trade(trade_id, self.wallet)

        def done(trade):
            self.busy = False
            payout = trade.get("pix_payout", {})
            self.status(
                f"Troca {trade['id']} concluída — Pix {payout.get('key', '')} "
                f"recebe R$ {payout.get('amount_brl', 0)}."
            )
            self.refresh()

        self.run_async(work, done)

    def toggle_node(self):
        if self.node_server is not None:
            server = self.node_server
            self.node_server = None
            self.node_btn.configure(text="Iniciar nó")
            self.node_state_var.set("Nó desligado")

            def stopper():
                server.shutdown()
                server.server_close()

            threading.Thread(target=stopper, daemon=True).start()
            self.status("Nó HTTP encerrado.")
            return

        try:
            port = int(self.port_var.get().strip())
        except ValueError:
            self.status("Porta inválida.", error=True)
            return
        try:
            NodeHandler.chain = self.chain
            NodeHandler.wallet = self.wallet
            NodeHandler.market = self.market
            NodeHandler.lock = self.lock
            server = ThreadingHTTPServer(("127.0.0.1", port), NodeHandler)
        except Exception as exc:
            self.status(f"Não foi possível iniciar: {exc}", error=True)
            return

        self.node_server = server
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.node_btn.configure(text="Parar nó")
        self.node_state_var.set(f"Nó ativo em http://127.0.0.1:{port}")
        self.status(f"Nó HTTP ouvindo na porta {port}.")

    def _on_close(self):
        if self.node_server is not None:
            server = self.node_server
            self.node_server = None
            server.shutdown()
            server.server_close()
        self.root.destroy()


def main():
    root = tk.Tk()
    SolarisGUI(root)
    root.mainloop()


if __name__ == "__main__":
    main()
