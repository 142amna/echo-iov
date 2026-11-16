"""Repository-root entry point; no installation needed."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
from echo_iov.runner import main

if __name__ == '__main__':
    raise SystemExit(main())
