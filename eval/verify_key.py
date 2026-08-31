"""Generate the human review pack for the answer key.

    python -m eval.verify_key

The answer key was traced by an AI assistant reading the corpus. Until two
people have independently confirmed each entry against the source text, it is a
draft, and every number scored against it is provisional.

This script does the mechanical half of that job: for each traced question it
pulls **the actual passage from the corpus** at every cited location and writes
it into a review sheet, so a reviewer reads what the document says rather than
hunting through 317 files.

It deliberately does not pull anything from `eval/probes/corpus_shape.py`. The
probe is our parser and may be wrong in the same way the key is wrong; checking
one against the other would confirm nothing. Reviewers check against the source
text only.

The reviewer's job is to answer, per question:

  * does the cited document actually say what the key claims it says?
  * does the path lead from the question to the answer?
  * is the answer the *only* defensible one, or is the set incomplete?

A reviewer who cannot confirm an entry marks it rejected and says why. Nobody
edits an answer to make the system score better - that is the one move that
would make the whole harness worthless.
"""

from __future__ import annotations

import json
import re
import textwrap
from pathlib import Path

from eval.answer_key import ANSWER_KEY_PATH, load_key, load_raw

PACK_DIR = Path(__file__).resolve().parent / "verification"

#: Characters of surrounding context to show around a cited location.
EXCERPT_CHARS = 700


def _units(doc_id: str):
    """Evidence units for one canonical document, as ingestion produced them.

    Ingestion is the only reader of the corpus in this project, so the review
    pack shows exactly the text the system itself sees. If ingestion is dropping
    something, the reviewer sees that too, which is worth knowing.
    """
    from extraction.src.parsers.pipeline import ingest_cached

    return [u for u in ingest_cached().evidence if u.canonical_doc_id == doc_id]


def corpus_passages(doc_id: str, locator: str | None = None) -> list[tuple[str, str]]:
    """(evidence_id, text) for a cited document, narrowed by locator if it matches."""
    units = _units(doc_id)
    if locator:
        wanted = re.sub(r"\s+", " ", locator.strip().lower())
        exact = [u for u in units if u.locator.lower() == wanted]
        if exact:
            return [(u.evidence_id, u.text) for u in exact]
    return [(u.evidence_id, u.text) for u in units]


def find_hop_evidence(
    doc_id: str, field: str | None, target: str | None, limit: int = 2
) -> list[tuple[str, str]]:
    """The passages that actually carry a claimed edge, best first.

    A naive "first passage mentioning the target" is useless here: every wiki
    page opens with an image whose alt text is the subject's own name, so the
    first two matches are the illustration and the title. The reviewer needs
    the infobox row.

    Ranked: the table row naming both the field and the target, then any
    passage naming both, then the field alone, then the target alone.
    """
    units = _units(doc_id)
    field_key = (field or "").lower().strip()
    target_key = (target or "").lower().strip()

    def rank(unit) -> int:
        text = unit.text.lower()
        has_field = bool(field_key) and field_key in text
        has_target = bool(target_key) and target_key in text
        is_row = unit.kind == "table_row"
        if is_row and has_field and has_target:
            return 0
        if has_field and has_target:
            return 1
        if is_row and has_target:
            return 2
        if has_field:
            return 3
        if has_target:
            return 4
        return 9

    ranked = sorted(
        ((rank(u), i, u) for i, u in enumerate(units)), key=lambda t: (t[0], t[1])
    )
    return [(u.evidence_id, u.text) for score, _, u in ranked if score < 9][:limit]


def find_supporting(doc_id: str, needles: list[str], limit: int = 2) -> list[tuple[str, str]]:
    """Passages containing any of the given strings, shortest first.

    Shortest first because a claimed value is usually stated in a table row or a
    single sentence, and a 2,800-character chapter that merely contains the
    string is the least useful thing to show a reviewer.
    """
    matches = [
        (evidence_id, text)
        for evidence_id, text in corpus_passages(doc_id)
        if any(needle.lower() in text.lower() for needle in needles if needle)
    ]
    matches.sort(key=lambda pair: len(pair[1]))
    return matches[:limit]


def _excerpt(text: str, focus: list[str]) -> str:
    """Trim a passage around the first focus string, or from the start."""
    flat = re.sub(r"\s+", " ", text).strip()
    if len(flat) <= EXCERPT_CHARS:
        return flat
    lowered = flat.lower()
    position = next(
        (lowered.find(f.lower()) for f in focus if f and f.lower() in lowered), -1
    )
    if position < 0:
        return flat[:EXCERPT_CHARS] + " ..."
    start = max(0, position - EXCERPT_CHARS // 3)
    return ("... " if start else "") + flat[start : start + EXCERPT_CHARS] + " ..."


def render_question(entry: dict) -> str:
    qid = entry["qid"]
    focus = [entry.get("answer", "")] + entry.get("acceptable", [])

    accepted = entry.get("accepted_answers", [])
    verification = entry.get("verification", {})
    lines = [
        f"## `{qid}`",
        "",
        f"**Question.** {entry['question']}",
        "",
        f"**Status.** `{verification.get('status', 'draft')}`"
        + (
            f" - reviewed by {', '.join(verification.get('reviewers', []))}"
            if verification.get("reviewers")
            else " - not yet reviewed"
        ),
        "",
    ]
    if verification.get("discrepancy"):
        lines += [
            f"> **OPEN DISCREPANCY.** {verification['discrepancy']}",
            "",
        ]

    if entry.get("answer_cardinality") == "any_of":
        lines += [
            f"**Key accepts any of {len(accepted)} answers** "
            f"(`answer_cardinality: any_of`). Check that the set is **complete** as "
            "well as that its members are right - an incomplete set marks correct "
            "answers wrong.",
            "",
        ]
        lines += [f"- `{a['answer']}`" for a in accepted]
        lines.append("")
    else:
        for a in accepted:
            aliases = (
                f" (also accepted: {', '.join('`' + x + '`' for x in a['aliases'])})"
                if a.get("aliases")
                else ""
            )
            lines += [f"**Key says the answer is.** `{a['answer']}`{aliases}", ""]

    paths = entry.get("acceptable_paths", [])
    lines += ["### Claimed path" + ("s" if len(paths) > 1 else ""), ""]
    if len(paths) > 1:
        lines += [
            f"{len(paths)} genuinely different routes reach this answer. Each should "
            "stand on its own.",
            "",
        ]
    hops = [h for path in paths for h in path.get("hops", [])]
    for step, hop in enumerate(hops, start=1):
        lines += [
            f"**Hop {step}.** `{hop['from']}` --[{hop['relation']}]--> `{hop['to']}`",
            f"  cited: `{hop['source']}`" + (f", field `{hop['field']}`" if hop.get("field") else ""),
        ]
        if hop.get("note"):
            lines.append(f"  note: {hop['note']}")
        lines.append("")

        if not corpus_passages(hop["source"]):
            lines += [
                "> **NO TEXT FOUND at this citation.** Ingestion returns nothing "
                "for this document. Flag this - the citation may be wrong, or the "
                "document may not be reaching the pipeline.",
                "",
            ]
            continue

        shown = find_hop_evidence(hop["source"], hop.get("field"), hop.get("to"))
        if not shown:
            lines += [
                f"> **Could not locate a passage naming both `{hop.get('field')}` "
                f"and `{hop.get('to')}` in `{hop['source']}`.** The citation may be "
                "wrong. Open the file and check before confirming.",
                "",
            ]
            continue

        focus_strings = [hop.get("to", ""), hop.get("field", "")] + focus
        for evidence_id, text in shown:
            lines += [
                f"> Corpus text at `{evidence_id}`:",
                "",
                textwrap.indent(_excerpt(text, focus_strings), "> "),
                "",
            ]

    for conflict in entry.get("conflicts", []):
        lines += [
            "### Claimed conflict",
            "",
            f"`{conflict.get('subject')}` --[{conflict.get('relation')}]--> "
            f"`{conflict.get('object') or '(a value)'}`  ",
            f"same tier: **{conflict.get('same_tier')}**  |  resolution: "
            f"**{conflict.get('resolution')}**  |  must surface: "
            f"**{conflict.get('must_surface')}**",
            "",
        ]
        if conflict.get("why_unresolvable"):
            lines += [f"> {conflict['why_unresolvable']}", ""]
        for record in conflict.get("claims", []):
            lines.append(
                f"- **{record.get('stance')}**: `{record.get('value') or '-'}` from "
                f"`{record.get('source')}` (tier {record.get('tier', '?')})"
            )
            if record.get("quote"):
                lines.append(f"  - key quotes: \"{record['quote']}\"")

            # An abstention has no value to search for - the whole point is
            # that the source declines to state one - so fall back to
            # distinctive words from the quoted text.
            value = str(record.get("value", "")).strip()
            needles = [value] if value and value != "not recorded" else []
            if not needles and record.get("quote"):
                needles = [
                    word
                    for word in re.findall(r"[A-Za-z]{6,}", record["quote"])[:3]
                ]
            found = find_supporting(record.get("source", ""), needles, limit=1)
            if found:
                lines.append(
                    f"  - corpus says: \"{_excerpt(found[0][1], needles)}\""
                )
            else:
                lines.append(
                    "  - **could not locate this in that document** - open the "
                    "file and check the citation before confirming"
                )
        lines.append("")

    if entry.get("notes"):
        lines += ["### Tracer's notes", "", f"> {entry['notes']}", ""]

    lines += [
        "### Reviewer sign-off",
        "",
        "| | Reviewer 1 | Reviewer 2 |",
        "|---|---|---|",
        "| name | | |",
        "| date | | |",
        "| answer correct? (yes / no / unsure) | | |",
        "| path correct? (yes / no / unsure) | | |",
        "| answer set complete? (yes / no / n/a) | | |",
        "| comments | | |",
        "",
        "**Verdict** (leave blank until both reviewers have filled the column above): ",
        "`confirmed` / `rejected` / `unresolved`",
        "",
        "If the two reviewers disagree, the verdict is `unresolved`. Investigate and "
        "record what settled it - do not average the two opinions, and do not change "
        "the answer to match the system's output.",
        "",
        "---",
        "",
    ]
    return "\n".join(lines)


def build_pack() -> Path:
    entries = load_raw()["questions"]

    lines = [
        "# Answer key verification pack",
        "",
        f"{len(entries)} traced questions require independent confirmation by "
        "**two** reviewers before any number scored against them may be quoted.",
        "",
        "## How to use this",
        "",
        "1. Two reviewers work **independently**. Do not compare notes until both "
        "   have filled in their column.",
        "2. For each question, read the corpus text quoted beneath each hop and "
        "   decide whether the document actually supports the claim.",
        "3. Check the citation itself, not just the excerpt - open the file if "
        "   anything looks off. The excerpt is a convenience, not the evidence.",
        "4. Mark `unsure` freely. An unsure entry is information; a guessed "
        "   confirmation destroys the thing this pack exists to protect.",
        "5. When both columns are filled, record the verdict and update "
        "   `verified_by` in `eval/answer_key.json` to a list of the two names.",
        "",
        "## The one rule",
        "",
        "> Never change an answer to make the system score better.",
        "",
        "If the system disagrees with a confirmed key entry, the system is wrong. "
        "If review shows the key itself was wrong, fix the key and say so in "
        "`docs/decisions.md` - being wrong cheaply is the process working, but "
        "quietly moving the target is not.",
        "",
        "The excerpts below come from the ingestion pipeline - the same text the "
        "system sees. They are **not** produced by `eval/probes/corpus_shape.py`; "
        "checking our parser against our parser would confirm nothing.",
        "",
        "---",
        "",
    ]
    lines += [render_question(entry) for entry in entries]

    PACK_DIR.mkdir(parents=True, exist_ok=True)
    path = PACK_DIR / "answer_key_review.md"
    path.write_text("\n".join(lines), encoding="utf-8")
    return path


def main() -> int:
    path = build_pack()
    key = load_key()
    print(f"wrote {path}")
    print(f"  {len(key)} traced questions")
    by_status: dict[str, list[str]] = {}
    for qid, entry in sorted(key.items()):
        by_status.setdefault(entry.verification.status, []).append(qid)
    for status, qids in sorted(by_status.items()):
        print(f"  {status:14s} {len(qids):2d}  {', '.join(qids)}")
    confirmed = [q for q, e in key.items() if e.verification.is_confirmed]
    print(f"  confirmed (2 reviewers, no open discrepancy): {len(confirmed)}/{len(key)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
