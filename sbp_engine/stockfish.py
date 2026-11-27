"""Locate the Stockfish binary used by the scripts."""
import os
import shutil


def stockfish_path():
    """Return $STOCKFISH_PATH if set, else `stockfish` found on PATH, else the bare name "stockfish"."""
    return os.environ.get("STOCKFISH_PATH") or shutil.which("stockfish") or "stockfish"
