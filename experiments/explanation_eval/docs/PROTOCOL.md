# First audit protocol (history)

**What this is.** The protocol of the first automated audit of the explanations: 40 outputs
(one explanation each from the proposed method and from ChessGPT for the 20 cases), reviewed
by two AI reviewers. That audit is not reported in the paper, and its reviews are not included
in this repository. The protocol is kept because the paper's judging inherits three things
from it:

- the **rubric**: the Faithfulness and Pedagogical Value anchors below, and the claim-level
  checking, are the `SYSTEM` prompt of `../judge_rubric/run_reviews.py`, which the gpt-oss-120b
  judge received verbatim;
- the **evidence**: python-chess checks and fixed-node Stockfish searches (`../evidence/`);
- the **analysis unit**: 17 distinct positions.

The paper's judging differs in the judge (one model, `gpt-oss-120b`), the number of
explanations (800) and the analysis (`../generation_llama_chessgpt/PROTOCOL.md`).

## Evidence and scope

The 20 case IDs are reviewed. Case 032 has no selected move: it is audited but excluded from
comparisons that need a selected alternative. Cases 001/039 and 033/037 repeat exact FENs, so
repeated-position scores are averaged within each system before summarising the 17 distinct
positions.

python-chess verifies board validity, legal moves, attacks, checks, captures, castling and
explicit move sequences. Stockfish runs with one thread, 64 MB hash and a fixed 200,000-node
budget per search, on the original position and on each recorded alternative. The engine
version, depths, nodes and principal variations are recorded, and evaluations are from
White's point of view (White is to move in every case). An attack is not proof of a forced
loss, a principal variation is a searched line rather than proof that every reply is forced,
and engine evaluations are bounded evidence; a material claim needs material or continuation
support, not a centipawn score alone.

## Reviewing

Each reviewer gets a separate anonymous request with the same evidence and rubric, and no
system labels, earlier scores, other reviews or reference answer. For each output, the reviewer
extracts the substantive claims and marks each supported, contradicted or unresolved against
the supplied evidence. Missing engine evidence is not proof of falsity. The engine's rejection
labels record what the evaluated player did; they do not prove the rejection was correct.

**Faithfulness:** 5 = substantive claims supported with appropriate qualifications; 4 =
accurate core with a minor issue; 3 = mixed support with an important omission or
overstatement; 2 = central claim contradicted or unsupported; 1 = predominantly false or
irrelevant.

**Pedagogical Value:** 5 = accurate, concrete and clear explanation of both alternatives; 4 =
useful concrete explanation with a minor gap; 3 = understandable but partial explanation; 2 =
vague or substantially misleading; 1 = irrelevant or fundamentally misleading.

Scores are ordinal automated assessments, not measurements of human learning. They are not
combined with scores from older evaluations that used a different protocol.
