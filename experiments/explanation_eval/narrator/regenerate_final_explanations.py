"""
regenerate_final_explanations.py
================================
Option (A): regenerate the FINAL (Neuro-Symbolic Harmony) condition's XAI
explanations the way the pipeline is *supposed* to work — ground the LLM in the
engine's TRUE geometry (computed here with python-chess), not the flawed stored
explanations (which hallucinate an "a8-h1 diagonal"). Then re-score with the
same gpt-oss-120b judge.

Pipeline per position:
  1. Compute the real discovered-exposure geometry for the considered move.
  2. Generate a fresh explanation with llama-3.3-70b-versatile grounded ONLY in
     that verified fact (tightened prompt: do not invent squares/diagonals).
  3. Score Faithfulness / Pedagogical with openai/gpt-oss-120b (geometry-aware rubric).

Usage:  ./venv/bin/python regenerate_final_explanations.py [max_rows]
Writes: evaluation_scores_final_regenerated.csv
"""

import os, csv, sys, json, re, time, statistics
import chess
from dotenv import load_dotenv
from openai import OpenAI

load_dotenv(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "..", ".env"))
client = OpenAI(api_key=os.getenv("GROQ_API_KEY"), base_url="https://api.groq.com/openai/v1")

GEN_MODEL   = "llama-3.3-70b-versatile"   # explanation generator (matches thesis)
JUDGE_MODEL = "openai/gpt-oss-120b"       # judge (matches original methodology)
INPUT_CSV   = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "cases", "thesis_results_appendix.csv")
MAX_ROWS    = int(sys.argv[1]) if len(sys.argv) > 1 else 0

PN = {chess.PAWN:"pawn", chess.KNIGHT:"knight", chess.BISHOP:"bishop",
      chess.ROOK:"rook", chess.QUEEN:"queen", chess.KING:"king"}


def compute_facts(fen, considered_san):
    """Return verified geometric facts: which friendly high-value piece the considered
    move newly exposes, and to which enemy slider (a real discovered-attack computation)."""
    board = chess.Board(fen)
    color = board.turn
    me  = "White" if color == chess.WHITE else "Black"
    opp = "Black" if color == chess.WHITE else "White"
    try:
        mv = board.parse_san(considered_san)
    except Exception:
        return None
    from_name = chess.square_name(mv.from_square)
    mover = board.piece_at(mv.from_square)
    b2 = board.copy(); b2.push(mv)

    facts = []
    for sq in chess.SQUARES:
        p = b2.piece_at(sq)
        if not (p and p.color == color and p.piece_type in (chess.QUEEN, chess.ROOK, chess.KING)):
            continue
        after  = set(b2.attackers(not color, sq))
        before = set(board.attackers(not color, sq)) if board.piece_at(sq) and board.piece_at(sq).color == color else set()
        for a in (after - before):
            ap = b2.piece_at(a)
            if ap and ap.piece_type in (chess.BISHOP, chess.ROOK, chess.QUEEN):
                facts.append(f"the {opp.lower()} {PN[ap.piece_type]} on {chess.square_name(a)} "
                             f"would then attack {me}'s {PN[p.piece_type]} on {chess.square_name(sq)}")
    return {"from": from_name, "mover": PN.get(mover.piece_type, "piece") if mover else "piece",
            "me": me, "facts": facts}


GEN_SYSTEM = ("You are a friendly, expert chess coach explaining to a beginner why an engine "
              "avoided a move. Use ONLY the verified facts provided. Do NOT invent squares, pieces, "
              "diagonals, or files that are not in the facts. Keep it to at most 3 sentences.")

JUDGE_SYSTEM = (
    "You are an expert, impartial evaluator for a research paper on Explainable AI in Chess. "
    "You will be given a chess scenario (FEN, trace data) and a generated XAI narrative. "
    "Score the narrative 1-5 for:\n"
    "1. Faithfulness (1-5): does it accurately reflect the engine trace (considered/rejected/selected move) "
    "AND the true board geometry implied by the FEN?\n"
    "2. Pedagogical Value (1-5): does it clearly explain the real chess geometry like a human coach?\n\n"
    'Return ONLY JSON: {"faithfulness": 5, "pedagogical_value": 4, "reasoning": "brief"}'
)


def chat(model, system, user, temp):
    for attempt in range(4):
        try:
            r = client.chat.completions.create(
                model=model,
                messages=[{"role": "system", "content": system}, {"role": "user", "content": user}],
                temperature=temp,
            )
            m = r.choices[0].message
            return (m.content or getattr(m, "reasoning", "") or "").strip()
        except Exception as e:
            print(f"    {model} attempt {attempt+1}: {e}"); time.sleep(3)
    return ""


def parse_scores(text):
    if not text:
        return None
    mt = re.search(r'\{[^{}]*"faithfulness"[^{}]*\}', text, re.DOTALL)
    try:
        d = json.loads(mt.group(0) if mt else text.strip().strip("`"))
        f, p = float(d["faithfulness"]), float(d["pedagogical_value"])
        if 1 <= f <= 5 and 1 <= p <= 5:
            return f, p, str(d.get("reasoning", ""))[:300]
    except Exception:
        return None
    return None


def generate_explanation(row, tr):
    facts = "; ".join(tr["facts"]) if tr["facts"] else \
        f"playing {row['Considered Move']} loses material for {tr['me']}"
    user = (f"The engine considered {row['Considered Move']} but rejected it (rule: {row['Blocked By']}) "
            f"and played {row['Selected Move']} instead.\n"
            f"Verified geometric fact(s): moving the {tr['mover']} from {tr['from']} — {facts}.\n"
            f"Explain to a beginner why {row['Considered Move']} was avoided and why {row['Selected Move']} is safer.")
    return chat(GEN_MODEL, GEN_SYSTEM, user, 0.4)


def score_explanation(row, expl):
    user = (f"FEN: {row['Starting FEN']}\nConsidered Move: {row['Considered Move']}\n"
            f"Rejected By Rule: {row['Blocked By']}\nSelected Move: {row['Selected Move']}\n"
            f"Generated Explanation: {expl}\n\nScore this explanation.")
    return parse_scores(chat(JUDGE_MODEL, JUDGE_SYSTEM, user, 0))


def main():
    rows = [r for r in csv.DictReader(open(INPUT_CSV))
            if (r.get("Blocked By") or "").strip() and r.get("Test ID") != "Test ID"]
    if MAX_ROWS:
        rows = rows[:MAX_ROWS]
    print(f"Regenerating + scoring {len(rows)} FINAL-condition explanations")
    print(f"  generator={GEN_MODEL}  judge={JUDGE_MODEL}\n")

    F, P, fails = [], [], 0
    with open("evaluation_scores_final_regenerated.csv", "w", newline="") as fo:
        w = csv.writer(fo); w.writerow(["Test ID", "Category", "Faithfulness", "Pedagogical Value",
                                        "Regenerated Explanation", "Reasoning"])
        for r in rows:
            tr = compute_facts(r["Starting FEN"], r["Considered Move"])
            if not tr:
                print(f"  {r['Test ID']}: could not parse move — skip"); fails += 1; continue
            expl = generate_explanation(r, tr)
            sc = score_explanation(r, expl)
            if sc:
                f_s, p_s, reason = sc
                F.append(f_s); P.append(p_s)
                w.writerow([r["Test ID"], r["Category"], f_s, p_s, expl, reason]); fo.flush()
                print(f"  {r['Test ID']}: F={f_s} P={p_s} | {expl[:90]}")
            else:
                fails += 1; print(f"  {r['Test ID']}: score FAILED")
            time.sleep(0.5)

    print("\n" + "=" * 60)
    if F:
        print(f"FINAL (regenerated)  n={len(F)}  fails={fails}")
        print(f"  Faithfulness : {statistics.mean(F):.2f} ± {statistics.pstdev(F):.2f}")
        print(f"  Pedagogical  : {statistics.mean(P):.2f} ± {statistics.pstdev(P):.2f}")
    else:
        print("No rows scored.")


if __name__ == "__main__":
    main()
