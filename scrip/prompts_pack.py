"""Static 3-stance chat prompt pack for pick issues (PRD B11.4, B10.6, Tracks 4.5 — no LLM)."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from scrip.ranker import Pick
from scrip.tracks import load_track

if TYPE_CHECKING:
    from scrip.config import ProfileConfig

SHARED_FOOTER = (
    "Explain mechanisms and context. Do not recommend buying or selling anything "
    "and do not give investment advice. Do not restate the excerpt back to me."
)

STANCES: tuple[tuple[str, str], ...] = (
    (
        "Explain my gap",
        "Explain, for someone who follows markets casually but is not a professional, "
        "the concepts in my open threads that this piece touches. Start from the mechanism. "
        "Then ask me 3 questions to check I understood.",
    ),
    (
        "Challenge my understanding",
        "Ask me to explain this piece back in my own words, one question at a time. "
        "After each answer, say what is missing or wrong, then ask the next question. "
        "Stop after 5 questions.",
    ),
    (
        "Connect to my past notes",
        "Relate this piece to the note titles above: what does it confirm, contradict or "
        "extend? Name the specific earlier piece. If none relates, say so.",
    ),
)


def build_chat_prompt_pack(
    pick: Pick,
    *,
    open_threads: list[dict[str, Any]] | None = None,
    recent_note_titles: list[str] | None = None,
    profile: ProfileConfig | None = None,
) -> str:
    """Build the collapsed <details> static chat prompt pack using the track catalog (B11.4, 4.5)."""
    it = pick.item
    sname = it.source_name or it.source_id
    threads = open_threads or []
    notes = recent_note_titles or []

    catalog_dir = profile.catalog_dir if profile is not None else None
    try:
        spec = load_track(it.track, catalog_dir=catalog_dir)
        stances = tuple((s.label, s.body) for s in spec.prompt_rules.prompt_pack_stances)
        footer = spec.prompt_rules.prompt_pack_footer
    except Exception:
        stances = STANCES
        footer = SHARED_FOOTER

    ordered_threads = sorted(
        threads,
        key=lambda t: (str(t.get("created") or ""), str(t.get("id") or "")),
        reverse=True,
    )[:5]
    threads_str = (
        ", ".join(f"{t.get('id')}: {t.get('concept')}" for t in ordered_threads)
        if ordered_threads
        else "none"
    )
    notes_str = ", ".join(notes[:5]) if notes else "none"

    header = (
        f"Title: {it.title}\n"
        f"Source: {sname}\n"
        f"Link: {it.url}\n"
        f"Excerpt: {it.excerpt}\n"
        f"Why Scrip picked it: {pick.why_picked}\n"
        f"My open threads: {threads_str}\n"
        f"What I read recently: {notes_str}"
    )

    lines = ["<details><summary>Chat prompt (paste into your LLM)</summary>", ""]
    for label, stance_body in stances:
        lines.append(f"**{label}**")
        lines.append("```")
        lines.append(header)
        lines.append("")
        lines.append(stance_body)
        lines.append("")
        lines.append(footer)
        lines.append("```")
        lines.append("")
    lines.append("</details>")
    return "\n".join(lines)
