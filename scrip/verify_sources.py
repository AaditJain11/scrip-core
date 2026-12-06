"""F1-style candidate source feed discovery and verification report (Tracks PRD section 7, T15).

Discovers feeds ONLY from HTML ``<link rel="alternate" type="application/rss+xml|atom+xml">``
tags on each candidate homepage — NEVER guesses feed URLs, NEVER enables any source automatically.
"""

from __future__ import annotations

import argparse
import os
import statistics
from dataclasses import dataclass
from html.parser import HTMLParser
from pathlib import Path
from typing import Any
from urllib.parse import urljoin

import yaml

from scrip.config import ArchiveConfig, SourceConfig
from scrip.sources.feeds import parse_feed_bytes
from scrip.sources.http import MAX_FEED_BYTES, MAX_HTML_BYTES, FetchError, PoliteHttpClient
from scrip.sources_mgmt import ResolverFn, SourceRejectedError, validate_public_https_url

_FEED_MIME_TYPES = frozenset(
    (
        "application/rss+xml",
        "application/atom+xml",
        "application/xml",
        "text/xml",
    )
)
_PAYWALL_MARKERS = (
    "subscribe to continue reading",
    "this post is for paid subscribers",
    "become a paid subscriber",
    "members-only story",
)


class _AlternateFeedParser(HTMLParser):
    """Extract <link rel='alternate' type='application/rss+xml|atom+xml' href='...'> tags."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.feed_hrefs: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag.lower() != "link":
            return
        amap = {k.lower(): (v or "").strip() for k, v in attrs}
        rels = {r.lower() for r in amap.get("rel", "").split()}
        mime = amap.get("type", "").split(";", 1)[0].strip().lower()
        href = amap.get("href", "")
        if "alternate" in rels and mime in _FEED_MIME_TYPES and href:
            self.feed_hrefs.append(href)


def discover_alternate_feeds(html_text: str, homepage_url: str) -> list[str]:
    """Return absolute feed URLs declared via <link rel='alternate'> (never guessed)."""
    parser = _AlternateFeedParser()
    parser.feed(html_text)
    parser.close()
    seen: set[str] = set()
    urls: list[str] = []
    for href in parser.feed_hrefs:
        abs_url = urljoin(homepage_url, href)
        if abs_url not in seen:
            seen.add(abs_url)
            urls.append(abs_url)
    return urls


def _looks_english(text: str) -> bool:
    letters = [ch for ch in text if ch.isalpha()]
    if not letters:
        return False
    ascii_letters = sum(1 for ch in letters if "a" <= ch.lower() <= "z")
    return (ascii_letters / len(letters)) >= 0.85


@dataclass
class VerificationResult:
    source_id: str
    name: str
    homepage: str
    discovered_feed_url: str | None
    http_status: int | None
    entries_count: int
    english_entries: int
    dated_entries: int
    median_excerpt_chars: int
    paywalled: bool
    verdict: str  # PASS or FAIL
    reason: str


def verify_candidate(
    entry: dict[str, Any],
    *,
    http: PoliteHttpClient,
    resolver_fn: ResolverFn | None = None,
) -> VerificationResult:
    """Verify one candidate homepage using <link rel='alternate'> discovery only."""
    sid = str(entry.get("id") or "")
    name = str(entry.get("name") or sid)
    homepage = str(entry.get("homepage") or "").strip()

    try:
        safe_home, _ = validate_public_https_url(homepage, resolver_fn=resolver_fn)
    except SourceRejectedError as exc:
        return VerificationResult(
            sid, name, homepage, None, None, 0, 0, 0, 0, False, "FAIL", f"homepage SSRF: {exc}"
        )

    try:
        home_res = http.get(safe_home, max_bytes=MAX_HTML_BYTES, check_robots=True)
    except Exception as exc:
        return VerificationResult(
            sid, name, safe_home, None, None, 0, 0, 0, 0, False, "FAIL", f"homepage fetch: {exc}"
        )

    home_html = home_res.content.decode("utf-8", errors="replace")
    discovered = discover_alternate_feeds(home_html, home_res.url)
    if not discovered:
        return VerificationResult(
            sid,
            name,
            safe_home,
            None,
            home_res.status_code,
            0,
            0,
            0,
            0,
            False,
            "FAIL",
            "no <link rel='alternate'> RSS/Atom feed declared",
        )

    feed_url = discovered[0]
    try:
        safe_feed, _ = validate_public_https_url(feed_url, resolver_fn=resolver_fn)
    except SourceRejectedError as exc:
        return VerificationResult(
            sid, name, safe_home, feed_url, None, 0, 0, 0, 0, False, "FAIL", f"feed SSRF: {exc}"
        )

    try:
        feed_res = http.get(safe_feed, max_bytes=MAX_FEED_BYTES, check_robots=False)
    except FetchError as exc:
        return VerificationResult(
            sid, name, safe_home, safe_feed, None, 0, 0, 0, 0, False, "FAIL", f"feed fetch: {exc}"
        )
    except Exception as exc:
        return VerificationResult(
            sid, name, safe_home, safe_feed, None, 0, 0, 0, 0, False, "FAIL", f"feed error: {exc}"
        )

    if feed_res.status_code != 200:
        return VerificationResult(
            sid,
            name,
            safe_home,
            safe_feed,
            feed_res.status_code,
            0,
            0,
            0,
            0,
            False,
            "FAIL",
            f"HTTP {feed_res.status_code}",
        )

    probe = SourceConfig(
        id=sid or "candidate",
        name=name,
        homepage=safe_home,
        feed_url=safe_feed,
        region=entry.get("region"),
        tier=str(entry.get("tier") or "trusted"),
        default_kind=str(entry.get("default_kind") or "analysis"),
        kind_mode=str(entry.get("kind_mode") or "auto"),
        access=str(entry.get("access") or "free"),
        topic_hints=list(entry.get("topic_hints") or []),
        archive=ArchiveConfig(enabled=False, type="none", url=None),
        enabled=True,
        track=str(entry.get("track") or "ai-ml"),
    )
    parsed = parse_feed_bytes(feed_res.content, probe, max_excerpt_chars=600, max_items=20)
    items = parsed.items
    entries_count = len(items)
    english_entries = sum(1 for it in items if _looks_english(f"{it.title} {it.excerpt}"))
    dated_entries = sum(1 for it in items if bool(it.published))
    ex_lens = [len(it.excerpt) for it in items]
    median_ex = int(statistics.median(ex_lens)) if ex_lens else 0
    paywalled = any(
        any(marker in (it.excerpt or "").lower() for marker in _PAYWALL_MARKERS) for it in items
    )

    reasons: list[str] = []
    if english_entries < 3:
        reasons.append(f"only {english_entries} English entries (< 3)")
    if dated_entries < 3:
        reasons.append(f"only {dated_entries} entries with valid dates (< 3)")
    if paywalled:
        reasons.append("paywall marker detected in excerpt")
    if median_ex < 80:
        reasons.append(f"thin excerpts (median {median_ex} chars < 80)")

    verdict = "PASS" if not reasons else "FAIL"
    return VerificationResult(
        source_id=sid,
        name=name,
        homepage=safe_home,
        discovered_feed_url=safe_feed,
        http_status=feed_res.status_code,
        entries_count=entries_count,
        english_entries=english_entries,
        dated_entries=dated_entries,
        median_excerpt_chars=median_ex,
        paywalled=paywalled,
        verdict=verdict,
        reason="ok" if verdict == "PASS" else "; ".join(reasons),
    )


def verify_candidates_file(
    candidates_path: str | Path,
    *,
    http: PoliteHttpClient | None = None,
    resolver_fn: ResolverFn | None = None,
    owner: str = "scrip-verifier",
) -> list[VerificationResult]:
    raw = yaml.safe_load(Path(candidates_path).read_text(encoding="utf-8"))
    if not isinstance(raw, list):
        raise ValueError(f"{candidates_path}: expected a YAML list of candidate sources")
    client = http or PoliteHttpClient(owner_github_username=owner, timeout_seconds=15)
    return [verify_candidate(entry, http=client, resolver_fn=resolver_fn) for entry in raw]


def render_verification_report(results: list[VerificationResult]) -> str:
    passed = sum(1 for r in results if r.verdict == "PASS")
    lines = [
        "# AI and Machine Learning Candidate Source Verification Report",
        "",
        f"Verified **{len(results)}** candidate homepage(s): **{passed} PASS**, "
        f"**{len(results) - passed} FAIL**.",
        "",
        "No sources were enabled automatically (T15). Review the passing feeds below before "
        "adding them to `scrip/presets/ai-ml/default.yaml`.",
        "",
        "| ID | Name | Discovered Feed | HTTP | Entries (EN / Dated) "
        "| Median Excerpt | Verdict | Notes |",
        "| --- | --- | --- | :---: | :---: | :---: | :---: | --- |",
    ]
    for r in results:
        feed_col = f"`{r.discovered_feed_url}`" if r.discovered_feed_url else "`null`"
        http_col = str(r.http_status) if r.http_status is not None else "err"
        lines.append(
            f"| `{r.source_id}` | {r.name} | {feed_col} | {http_col} | "
            f"{r.entries_count} ({r.english_entries}/{r.dated_entries}) | "
            f"{r.median_excerpt_chars} chars | **{r.verdict}** | {r.reason} |"
        )
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Verify candidate sources via <link rel='alternate'> feed discovery."
    )
    parser.add_argument(
        "--candidates",
        default="scrip/presets/ai-ml/candidates.yaml",
        help="Path to candidate sources YAML file.",
    )
    args = parser.parse_args(argv)
    owner = os.environ.get("GITHUB_REPOSITORY_OWNER", "scrip-verifier") or "scrip-verifier"
    results = verify_candidates_file(args.candidates, owner=owner)
    report = render_verification_report(results)
    print(report)

    summary_path = os.environ.get("GITHUB_STEP_SUMMARY", "").strip()
    if summary_path:
        with open(summary_path, "a", encoding="utf-8") as fh:
            fh.write(report)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
