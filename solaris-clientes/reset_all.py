# language: Python 3.9+, file: reset_all.py — zera todas as cadeias locais e o mercado
"""Devolve os 20.000.000 SLS ao genesis em todas as copias locais."""
import sys
from pathlib import Path

DESKTOP = Path(r"C:\Users\ADMIN\Desktop")
CORE = DESKTOP / "solaris-coin"
CLIENT = DESKTOP / "solaris-clientes"

sys.path.insert(0, str(CORE))
from src.blockchain import Blockchain  # noqa: E402
from src.config import COIN_UNITS, GENESIS_PRIVATE_KEY  # noqa: E402
from src.wallet import Wallet  # noqa: E402

CHAINS = [
    CORE / "data",
    CLIENT / "data" / "chain",
    CLIENT / "ClienteGUI" / "data" / "chain",
    CLIENT / "Cliente" / "data" / "chain",
]
MARKETS = [
    CORE / "data" / "market.json",
    CLIENT / "data" / "market.json",
    CLIENT / "ClienteGUI" / "data" / "market.json",
    CLIENT / "Cliente" / "data" / "market.json",
]


def main() -> None:
    if "--yes" not in sys.argv:
        print("Isto apaga transacoes, ofertas, trocas e saldos em todas as cadeias locais.")
        print("Confirme com: python reset_all.py --yes")
        return
    genesis = Wallet(GENESIS_PRIVATE_KEY)
    for path in CHAINS:
        chain = Blockchain(data_dir=path)
        chain.reset()
        total = sum(entry["amount"] for entry in chain.utxo_set().values())
        print(f"{path.name}: altura 0, total {total / COIN_UNITS:,.0f} SLS")
    for path in MARKETS:
        if path.exists():
            path.unlink()
            print("mercado limpo:", path)
    print("Genesis:", genesis.address)


if __name__ == "__main__":
    main()
