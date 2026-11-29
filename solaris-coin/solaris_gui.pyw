# language: Python 3.9+, file: solaris_gui.pyw — inicializador silencioso da GUI (.pyw nao abre console)
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

from src.gui import main  # noqa: E402

main()
