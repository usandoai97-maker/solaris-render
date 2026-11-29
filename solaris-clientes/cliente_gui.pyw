# inicia a GUI do cliente sem abrir console
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from cliente_gui import main  # noqa: E402

main()
