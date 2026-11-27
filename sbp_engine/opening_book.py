"""
opening_book.py
================
A lightweight, transparent opening book for the SBP Neuro-Symbolic Engine.
Contains predefined lines for specific openings selected for the thesis.

When the board's EPD (Extended Position Description) matches a known position, 
it randomly selects from the available book moves. If the opponent deviates, 
it returns None, handing control back to the SBP B-threads seamlessly.
"""

import chess
import random

# Predefined opening lines in SAN format.
# These act as the engine's repertoire for both White and Black.
OPENING_LINES = {
    # ⚔️ Tactical / Sharp
    "Italian Game": ["e4", "e5", "Nf3", "Nc6", "Bc4", "Bc5", "c3", "Nf6", "d3", "d6", "O-O", "O-O"],
    
    # ♟️ Strategic / Positional
    "Ruy Lopez": ["e4", "e5", "Nf3", "Nc6", "Bb5", "a6", "Ba4", "Nf6", "O-O", "Be7", "Re1", "b5", "Bb3", "d6"],
    "Queens Gambit": ["d4", "d5", "c4", "e6", "Nc3", "Nf6", "Bg5", "Be7", "e3", "O-O", "Nf3", "Nbd7"],
    
    # 🛡️ Low Theory / Solid
    "London System (vs d5)": ["d4", "d5", "Bf4", "Nf6", "e3", "e6", "Nf3", "Bd6", "Bg3", "O-O", "Nbd2", "b6", "Bd3"],
    "London System (vs Nf6)": ["d4", "Nf6", "Bf4", "g6", "e3", "Bg7", "Nf3", "O-O", "h3", "d6", "Be2", "c5", "c3"],
    
    # 🏹 Flexible / Attacking
    "Kings Indian Attack": ["Nf3", "Nf6", "g3", "d5", "Bg2", "e6", "O-O", "Be7", "d3", "O-O", "Nbd2", "c5", "e4"],
    "Kings Gambit": ["e4", "e5", "f4", "exf4", "Nf3", "g5", "h4", "g4", "Ne5", "Nf6", "d4", "d6", "Nd3"]
}

def _build_book():
    """Compiles the opening lines into a dictionary mapping EPDs to possible moves."""
    book = {}
    for name, moves in OPENING_LINES.items():
        board = chess.Board()
        for san in moves:
            epd = board.epd()
            if epd not in book:
                book[epd] = []
            if san not in book[epd]:
                book[epd].append(san)
            board.push_san(san)
    return book

# Compile book at import time
_COMPILED_BOOK = _build_book()

def get_book_move(board: chess.Board) -> str:
    """
    Given a board state, returns a book move in SAN format if one exists.
    Returns None if the position is out of book.
    """
    epd = board.epd()
    if epd in _COMPILED_BOOK:
        # Return a random move from the available valid book moves for this position
        return random.choice(_COMPILED_BOOK[epd])
    return None
