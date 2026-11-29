# language: Python 3.9+, file: src/cli.py — interface de linha de comando da Solaris Coin
"""CLI: init, address, balance, send, chain, info, gui, node, reset."""
import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from src.blockchain import Blockchain  # noqa: E402
from src.config import (  # noqa: E402
    CHAIN_FILE,
    COIN_UNITS,
    GENESIS_PRIVATE_KEY,
    MIN_FEE,
    WALLET_FILE,
)
from src.transaction import Transaction  # noqa: E402
from src.wallet import Wallet  # noqa: E402


def _money(sats: int) -> str:
    return f"{sats / COIN_UNITS:.8f} SLS"


def cmd_init(_args):
    chain = Blockchain()
    if WALLET_FILE.exists():
        wallet = Wallet.load(WALLET_FILE)
        print("Carteira existente:", wallet.address)
    else:
        wallet = Wallet()
        wallet.save(WALLET_FILE)
        print("Carteira criada:", wallet.address)
    print("Altura da cadeia:", len(chain.chain) - 1)
    print("Dados:", chain.chain_file)


def cmd_address(_args):
    if not WALLET_FILE.exists():
        print("Sem carteira. Rode: python src/cli.py init")
        return
    wallet = Wallet.load(WALLET_FILE)
    print("Endereco :", wallet.address)
    print("Publica  :", wallet.public_key_hex)


def cmd_balance(args):
    chain = Blockchain()
    address = args.address
    if not address:
        if not WALLET_FILE.exists():
            print("Sem carteira. Rode: python src/cli.py init")
            return
        address = Wallet.load(WALLET_FILE).address
    print(address, "->", _money(chain.balance(address)))


def cmd_send(args):
    if not WALLET_FILE.exists():
        print("Sem carteira. Rode: python src/cli.py init")
        return
    chain = Blockchain()
    wallet = Wallet.load(WALLET_FILE)
    amount = int(round(args.amount * COIN_UNITS))
    if amount <= 0:
        print("Valor deve ser maior que zero.")
        return
    needed = amount + MIN_FEE
    utxos = sorted(chain.spendable(wallet.address), key=lambda e: e["amount"])
    chosen, total = [], 0
    for entry in utxos:
        chosen.append(entry)
        total += entry["amount"]
        if total >= needed:
            break
    if total < needed:
        print(f"Saldo insuficiente: {_money(total)} < {_money(needed)}")
        return

    inputs = [
        {
            "prev_txid": entry["txid"],
            "prev_index": entry["index"],
            "pubkey": wallet.public_key_hex,
        }
        for entry in chosen
    ]
    outputs = [{"address": args.address, "amount": amount}]
    change = total - amount - MIN_FEE
    if change > 0:
        outputs.append({"address": wallet.address, "amount": change})

    tx = Transaction(inputs, outputs)
    signature = wallet.sign(tx.core_bytes())
    for tx_in in tx.inputs:
        tx_in["signature"] = signature
    chain.submit_transaction(tx)
    block, _ = chain.mine_block(wallet)
    print("Transacao confirmada:", tx.txid)
    print("Bloco:", block.index, "Hash:", block.hash)
    print("Para:", args.address, _money(amount))


def cmd_chain(args):
    chain = Blockchain()
    for block in chain.chain[-args.last :]:
        print(
            f"#{block.index} {block.hash[:16]}... "
            f"txs={len(block.txs)} nonce={block.nonce}"
        )
    print("Mempool:", len(chain.mempool), "transacoes")


def cmd_info(_args):
    print(json.dumps(Blockchain().info(), indent=2, ensure_ascii=False))


def cmd_gui(_args):
    from src.gui import main as gui_main

    gui_main()


def cmd_node(args):
    from src.node import main as node_main

    sys.argv = ["node", "--port", str(args.port), "--host", args.host]
    if args.data_dir:
        sys.argv += ["--data-dir", args.data_dir]
    node_main()


def cmd_reset(args):
    if not args.yes:
        print("Isto apaga a cadeia local e a carteira. Confirme com --yes")
        return
    # Remove o arquivo antes de instanciar: a cadeia antiga nao passa
    # na validacao do novo genesis.
    CHAIN_FILE.unlink(missing_ok=True)
    Blockchain()
    Wallet(GENESIS_PRIVATE_KEY).save(WALLET_FILE)
    print("Cadeia reiniciada no genesis.")
    print("Carteira local agora e a carteira do genesis (20.000.000 SLS).")


def main() -> None:
    parser = argparse.ArgumentParser(description="Solaris Coin CLI")
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("init", help="cria carteira e inicializa a cadeia")
    sub.add_parser("address", help="mostra endereco e chave publica")

    p_balance = sub.add_parser("balance", help="consulta saldo")
    p_balance.add_argument("address", nargs="?")

    p_send = sub.add_parser("send", help="envia SLS para um endereco")
    p_send.add_argument("address")
    p_send.add_argument("amount", type=float, help="valor em SLS")

    p_chain = sub.add_parser("chain", help="lista os ultimos blocos")
    p_chain.add_argument("--last", type=int, default=10)

    sub.add_parser("info", help="estado da rede local")
    sub.add_parser("gui", help="abre a interface desktop")

    p_node = sub.add_parser("node", help="inicia o no HTTP")
    p_node.add_argument("--port", type=int, default=8545)
    p_node.add_argument("--host", default="127.0.0.1")
    p_node.add_argument("--data-dir", default=None)

    p_reset = sub.add_parser("reset", help="apaga cadeia e carteira locais")
    p_reset.add_argument("--yes", action="store_true")

    args = parser.parse_args()
    commands = {
        "init": cmd_init,
        "address": cmd_address,
        "balance": cmd_balance,
        "send": cmd_send,
        "chain": cmd_chain,
        "info": cmd_info,
        "gui": cmd_gui,
        "node": cmd_node,
        "reset": cmd_reset,
    }
    commands[args.command](args)


if __name__ == "__main__":
    main()
