# language: Python 3.9+, file: src/config.py — parametros da rede Solaris Coin (prototipo local)
import os
from pathlib import Path

COIN_NAME = "Solaris Coin"
TICKER = "SLS"
VERSION = "0.1.0"

COIN_UNITS = 100_000_000          # 1 SLS = 100.000.000 sats
DIFFICULTY = 3                    # zeros hex no inicio do hash; aumente para minerar mais devagar
GENESIS_TIMESTAMP = 1_700_000_000  # fixo: genesis determinístico
GENESIS_PRIVATE_KEY = "11" * 32   # chave fixa do endereço que recebe o genesis
TOTAL_SUPPLY = 20_000_000 * COIN_UNITS
GENESIS_REWARD = TOTAL_SUPPLY       # todo o suprimento nasce no genesis

INITIAL_SUBSIDY = 0                 # nenhuma emissao nova: 20M exatos, nem mais nem menos
HALVING_INTERVAL = 210_000
MIN_FEE = 1_000                   # sats, taxa minima de transacao
ADDRESS_VERSION = 0x1E            # byte de versao do endereco Base58Check

# Emissao semanal: 2000 a 5000 SLS sorteados no inicio de cada semana ISO.
WEEKLY_MIN_COINS = 2_000
WEEKLY_MAX_COINS = 5_000

# Taxa de 0,1% aplicada em toda troca P2P.
MARKET_FEE_RATE = 0.01

SLS_PRICE_BRL = 0.0001        # preco inicial por SLS
PRICE_INCREMENT_BRL = 0.0001  # +R$ 0,0001 no preco por compra, aplicado por hora
MIN_PURCHASE_BRL = 0.01       # compra minima de R$ 0,01
INITIAL_RELEASE = 2_000       # SLS liberados no inicio
WEEKLY_RELEASE = 2_000        # liberados por semana apos a primeira compra

# Credencial do Mercado Livre / Mercado Pago. Nunca vai para o git.
MP_TOKEN_ENV = "MERCADO_LIVRE_TOKEN"
MP_API_BASE = "https://api.mercadopago.com"
MP_NOTIFICATION_URL = os.environ.get("MP_NOTIFICATION_URL", "").strip()

DATA_DIR = Path(__file__).resolve().parent.parent / "data"
CHAIN_FILE = DATA_DIR / "chain.json"
WALLET_FILE = DATA_DIR / "wallet.json"
MARKET_FILE = DATA_DIR / "market.json"
