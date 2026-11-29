# inicia o vigilancia sem console
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from servidor_24h import main  # noqa: E402

main()
