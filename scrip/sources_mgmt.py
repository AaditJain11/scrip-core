"""Steering (/more, /mute) and source management (/source add|drop|tier) commands (F6a)."""

from __future__ import annotations

import ipaddress
import logging
import os
import socket
import tempfile
from collections.abc import Callable
from datetime import date, timedelta
from pathlib import Path
from typing import Any
from urllib.parse import urljoin, urlsplit

import requests
import yaml

from scrip.config import ArchiveConfig, ProfileConfig, SourceConfig, load_sources
from scrip.sources.feeds import parse_feed_bytes
from scrip.sources.http import MAX_FEED_BYTES, FetchError, PoliteHttpClient

logger = logging.getLogger(__name__)

MAX_SOURCES = 40
_ALLOWED_REGIONS = frozenset(("india", "global"))
_ALLOWED_TIERS = frozenset(("core", "trusted", "experimental"))
_MAX_REDIRECTS = 5
_RETRY_5XX_STATUSES = frozenset((500, 502, 503, 504))

ResolverFn = Callable[[str, int], list[str]]


class SourcesYamlCommentError(RuntimeError):
    """Raised per R41 when sources.yaml contains comment lines that safe_dump would drop."""


class SourceRejectedError(ValueError):
    """Raised when a /source add request fails R40/B13.3 validation or fetch."""


def _default_resolver(host: str, port: int) -> list[str]:
    infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    ips: list[str] = []
    for info in infos:
        sockaddr = info[4]
        if sockaddr and sockaddr[0] not in ips:
            ips.append(str(sockaddr[0]))
    return ips


def _is_public_ip(ip_str: str) -> bool:
    try:
        ip = ipaddress.ip_address(ip_str)
    except ValueError:
        return False
    if (
        ip.is_private
        or ip.is_loopback
        or ip.is_link_local
        or ip.is_multicast
        or ip.is_reserved
        or ip.is_unspecified
    ):
        return False
    return bool(ip.is_global)


def validate_public_https_url(
    raw_url: str,
    *,
    resolver_fn: ResolverFn | None = None,
) -> tuple[str, str]:
    """R40: enforce https, port 443 or absent, and public-only DNS resolution."""
    url = raw_url.strip()
    parts = urlsplit(url)
    if parts.scheme.lower() != "https":
        raise SourceRejectedError("URL must use https")
    if not parts.hostname:
        raise SourceRejectedError("URL is missing a host")
    try:
        port = parts.port
    except ValueError as exc:
        raise SourceRejectedError("URL has an invalid port") from exc
    if port is not None and port != 443:
        raise SourceRejectedError("only port 443 is allowed")

    host = parts.hostname.lower()
    resolve = resolver_fn or _default_resolver
    try:
        ips = resolve(host, 443)
    except Exception as exc:
        raise SourceRejectedError(f"could not resolve host '{host}'") from exc
    if not ips:
        raise SourceRejectedError(f"could not resolve host '{host}'")
    for ip_str in ips:
        if not _is_public_ip(ip_str):
            raise SourceRejectedError(f"host '{host}' resolves to a non-public address")
    return url, host


def _read_bounded_bytes(resp: requests.Response, max_bytes: int) -> bytes:
    chunks: list[bytes] = []
    total = 0
    if hasattr(resp, "iter_content"):
        for chunk in resp.iter_content(chunk_size=16384):
            if not chunk:
                continue
            total += len(chunk)
            if total > max_bytes:
                raise SourceRejectedError("feed exceeds 5 MB size limit")
            chunks.append(chunk)
        return b"".join(chunks)
    raw = getattr(resp, "content", b"") or b""
    if len(raw) > max_bytes:
        raise SourceRejectedError("feed exceeds 5 MB size limit")
    return bytes(raw)


def fetch_feed_with_safe_redirects(
    raw_url: str,
    *,
    http: PoliteHttpClient,
    resolver_fn: ResolverFn | None = None,
) -> tuple[str, bytes]:
    """Fetch a feed under B7.1 (no robots check) while validating every redirect hop (R40)."""
    cur_url, _ = validate_public_https_url(raw_url, resolver_fn=resolver_fn)
    headers = {"User-Agent": http.user_agent}

    for hop in range(_MAX_REDIRECTS + 1):
        try:
            resp = http.session.get(
                cur_url,
                headers=headers,
                timeout=http.timeout,
                stream=True,
                allow_redirects=False,
            )
        except requests.RequestException as exc:
            raise SourceRejectedError(f"network error fetching feed: {str(exc)[:100]}") from exc

        status = int(getattr(resp, "status_code", 0))
        resp_headers = getattr(resp, "headers", None) or {}
        if status in (301, 302, 303, 307, 308):
            if hop >= _MAX_REDIRECTS:
                raise SourceRejectedError("too many redirects")
            loc = resp_headers.get("Location") or resp_headers.get("location")
            if not loc:
                raise SourceRejectedError("redirect missing Location header")
            next_url = urljoin(cur_url, str(loc).strip())
            cur_url, _ = validate_public_https_url(next_url, resolver_fn=resolver_fn)
            continue

        if status < 200 or status >= 300:
            raise SourceRejectedError(f"HTTP {status} fetching feed")

        raw_bytes = _read_bounded_bytes(resp, MAX_FEED_BYTES)
        return cur_url, raw_bytes

    raise SourceRejectedError("too many redirects")


def load_sources_yaml_no_comments(sources_path: Path) -> list[dict[str, Any]]:
    """R41: load sources.yaml and stop if any comment line exists."""
    raw_text = sources_path.read_text(encoding="utf-8")
    for line in raw_text.splitlines():
        if line.lstrip().startswith("#"):
            raise SourcesYamlCommentError(
                "sources.yaml contains comment lines; refusing to rewrite and drop comments (R41)."
            )
    data = yaml.safe_load(raw_text)
    if not isinstance(data, list):
        raise ValueError("sources.yaml must be a YAML list")
    return data


def save_sources_yaml_validated(
    sources_path: Path,
    data: list[dict[str, Any]],
    *,
    allowed_topics: list[str],
) -> None:
    """R41: dump sources.yaml preserving order, validate with load_sources(), replace atomically."""
    dumped = yaml.safe_dump(
        data,
        sort_keys=False,
        default_flow_style=False,
        allow_unicode=True,
    )
    fd, tmp_name = tempfile.mkstemp(
        prefix=".sources_", suffix=".yaml", dir=str(sources_path.parent)
    )
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(dumped)
        # Validate with exact same schema check as load_sources() before committing
        load_sources(tmp_path, allowed_topics=allowed_topics)
        os.replace(tmp_path, sources_path)
    except Exception:
        if tmp_path.exists():
            tmp_path.unlink()
        raise


def handle_steering_command(
    command: str,
    args: str,
    *,
    profile: ProfileConfig,
    steering: dict[str, Any],
    today_str: str,
) -> tuple[bool, str]:
    """B13.3 + R42 + R43: handle /more <topic> and /mute <topic> (one state per topic)."""
    tokens = args.strip().split()
    valid_list = ", ".join(profile.topics)
    if len(tokens) != 1:
        return False, f"Unknown topic. Valid topics: {valid_list}."

    topic = tokens[0].lower()
    if topic not in profile.topics:
        return False, f"Unknown topic `{tokens[0]}`. Valid topics: {valid_list}."

    today = date.fromisoformat(today_str)
    more_map = steering.setdefault("more", {})
    mute_map = steering.setdefault("mute", {})

    if command == "more":
        until = (today + timedelta(days=profile.limits.more_days)).isoformat()
        more_map[topic] = until
        mute_map.pop(topic, None)
        return True, f"Boosting {topic} until {until}."

    until = (today + timedelta(days=profile.limits.mute_days)).isoformat()
    mute_map[topic] = until
    more_map.pop(topic, None)
    return True, f"Muting {topic} until {until}."


def _reject(reason: str) -> tuple[bool, str]:
    clean = reason.strip().rstrip(".")
    return False, f"Rejected: {clean}."


def handle_source_command(
    args: str,
    *,
    profile: ProfileConfig,
    sources_path: Path,
    http: PoliteHttpClient | None = None,
    resolver_fn: ResolverFn | None = None,
) -> tuple[bool, str]:
    """B13.3 + R13 + R40 + R41 + R42: handle /source add|drop|tier."""
    tokens = args.strip().split()
    if not tokens:
        return _reject("missing /source subcommand (expected add, drop, or tier)")

    sub = tokens[0].lower()
    try:
        raw_sources = load_sources_yaml_no_comments(sources_path)
    except SourcesYamlCommentError as exc:
        logger.warning("%s", exc)
        return _reject(str(exc))

    valid_ids = [str(s.get("id", "")) for s in raw_sources if isinstance(s, dict)]

    if sub == "drop":
        if len(tokens) != 2:
            return _reject("usage: /source drop <source id>")
        target_id = tokens[1].lower()
        target = next(
            (s for s in raw_sources if isinstance(s, dict) and str(s.get("id")) == target_id),
            None,
        )
        if target is None:
            return (
                False,
                f"Unknown source `{tokens[1]}`. Valid sources: {', '.join(valid_ids)}.",
            )
        target["enabled"] = False
        save_sources_yaml_validated(sources_path, raw_sources, allowed_topics=profile.topics)
        return True, f"Disabled source {target_id}."

    if sub == "tier":
        if len(tokens) != 3:
            return _reject("usage: /source tier <source id> <core|trusted|experimental>")
        target_id = tokens[1].lower()
        new_tier = tokens[2].lower()
        if new_tier not in _ALLOWED_TIERS:
            return _reject("tier must be one of core, trusted, experimental")
        target = next(
            (s for s in raw_sources if isinstance(s, dict) and str(s.get("id")) == target_id),
            None,
        )
        if target is None:
            return (
                False,
                f"Unknown source `{tokens[1]}`. Valid sources: {', '.join(valid_ids)}.",
            )
        target["tier"] = new_tier
        save_sources_yaml_validated(sources_path, raw_sources, allowed_topics=profile.topics)
        return True, f"Set {target_id} to {new_tier}."

    if sub == "add":
        if len(tokens) not in (4, 5):
            return _reject(
                "usage: /source add <https feed url> <track> "
                "<core|trusted|experimental> [india|global]"
            )
        catalog = profile.get_catalog()
        raw_url = tokens[1]
        tok2 = tokens[2].lower()
        tok3 = tokens[3].lower()

        if len(tokens) == 4 and tok2 in _ALLOWED_REGIONS and tok3 in _ALLOWED_TIERS:
            # Backward-compatible legacy finance form: /source add <url> <india|global> <tier>
            raw_track = "finance"
            raw_tier = tok3
            raw_region: str | None = tok2
        else:
            raw_track = tok2
            raw_tier = tok3
            if raw_track not in catalog:
                return _reject(
                    f"unknown track '{raw_track}' (expected one of {', '.join(sorted(catalog))})"
                )
            if raw_tier not in _ALLOWED_TIERS:
                return _reject("tier must be core, trusted, or experimental")
            spec = catalog[raw_track]
            if spec.region_enabled:
                if len(tokens) != 5:
                    return _reject(
                        f"region (india or global) is required for track '{raw_track}'"
                    )
                raw_region = tokens[4].lower()
                if raw_region not in _ALLOWED_REGIONS:
                    return _reject("region must be india or global")
            else:
                if len(tokens) == 5:
                    return _reject(f"region is not allowed for track '{raw_track}'")
                raw_region = None
        if len(raw_sources) >= MAX_SOURCES:
            return _reject(f"maximum of {MAX_SOURCES} sources reached")

        try:
            validated_url, host = validate_public_https_url(raw_url, resolver_fn=resolver_fn)
        except SourceRejectedError as exc:
            return _reject(str(exc))

        host_no_www = host.removeprefix("www.")
        src_id = host_no_www.replace(".", "-")[:30].rstrip("-")
        if not src_id:
            return _reject("could not derive valid source id from host")
        if src_id in valid_ids:
            return _reject(f"source id '{src_id}' already exists")
        existing_urls = {
            str(s.get("feed_url") or "").strip().rstrip("/")
            for s in raw_sources
            if isinstance(s, dict)
        }
        if validated_url.rstrip("/") in existing_urls:
            return _reject("feed URL already exists")

        client = http or PoliteHttpClient(
            profile.owner_github_username,
            timeout_seconds=profile.limits.fetch_timeout_seconds,
        )
        try:
            final_url, raw_bytes = fetch_feed_with_safe_redirects(
                validated_url, http=client, resolver_fn=resolver_fn
            )
        except SourceRejectedError as exc:
            return _reject(str(exc))

        probe_cfg = SourceConfig(
            id=src_id,
            name=host_no_www,
            homepage=f"https://{host}",
            feed_url=final_url,
            region=raw_region,
            tier=raw_tier,
            default_kind="analysis",
            kind_mode="auto",
            access="unknown",
            topic_hints=[],
            archive=ArchiveConfig(enabled=False, type="none", url=None),
            enabled=True,
            track=raw_track,
        )
        try:
            parsed = parse_feed_bytes(
                raw_bytes,
                probe_cfg,
                timezone=profile.timezone,
                max_excerpt_chars=profile.max_excerpt_chars,
                max_items=profile.limits.max_items_per_feed,
            )
        except FetchError as exc:
            return _reject(str(exc))

        if len(parsed.items) < 1:
            return _reject("feed returned 0 entries")

        name = (parsed.feed_title or "").strip()[:60] or host_no_www
        homepage = f"https://{host}"
        if parsed.feed_link:
            lp = urlsplit(parsed.feed_link.strip())
            if lp.scheme.lower() in ("http", "https") and lp.hostname:
                homepage = (
                    "https://" + parsed.feed_link.strip()[len("http://") :]
                    if lp.scheme.lower() == "http"
                    else parsed.feed_link.strip()
                )

        new_entry = {
            "id": src_id,
            "name": name,
            "homepage": homepage,
            "feed_url": final_url,
            "track": raw_track,
            "region": raw_region,
            "tier": raw_tier,
            "default_kind": "analysis",
            "kind_mode": "auto",
            "access": "unknown",
            "topic_hints": [],
            "archive": {"enabled": False, "type": "none", "url": None},
            "enabled": True,
        }
        raw_sources.append(new_entry)
        save_sources_yaml_validated(sources_path, raw_sources, allowed_topics=profile.topics)

        first_titles = [it.title for it in parsed.items[:3]]
        return True, f"Added source {src_id}. First titles: {' | '.join(first_titles)}"

    return _reject(f"unknown /source subcommand '{sub}'")


def handle_split_command(
    args_text: str,
    profile: ProfileConfig,
    *,
    repo_root: Path = Path("."),
) -> tuple[bool, str]:
    """Handle /split command (Tracks section 5): rewrite track_mix in profile.yaml."""
    usage = (
        "Invalid /split command. Use `/split <track>=<pct> <track>=<pct>` "
        "(multiples of 10, each at least 10, summing to 100) or `/split <track> <pct>` "
        "when exactly two tracks are active."
    )
    tokens = (args_text or "").strip().split()
    if not tokens:
        return False, usage

    active = profile.active_tracks()
    configured = set(profile.tracks.keys())
    catalog = profile.get_catalog()
    parsed_pcts: dict[str, int] = {}

    if len(tokens) == 2 and "=" not in tokens[0] and "=" not in tokens[1]:
        if len(active) != 2:
            return False, (
                f"Shorthand `/split <track> <pct>` requires exactly two active tracks "
                f"(currently active: {', '.join(active)}). {usage}"
            )
        t_given = tokens[0].strip().lower()
        if t_given not in active:
            return False, (
                f"Unknown or inactive track `{t_given}`. "
                f"Active tracks: {', '.join(active)}. {usage}"
            )
        try:
            pct = int(tokens[1])
        except ValueError:
            return False, usage
        if pct < 10 or pct > 90 or pct % 10 != 0:
            return False, usage
        other = [t for t in active if t != t_given][0]
        parsed_pcts[t_given] = pct
        parsed_pcts[other] = 100 - pct
    else:
        for tok in tokens:
            if "=" not in tok:
                return False, usage
            k_raw, v_raw = tok.split("=", 1)
            tid = k_raw.strip().lower()
            if not tid or tid not in catalog or tid not in configured:
                valid_t = (
                    ", ".join(sorted(configured)) if configured else ", ".join(sorted(catalog))
                )
                return False, (
                    f"Unknown or unconfigured track `{tid}`. "
                    f"Configured tracks: {valid_t}. {usage}"
                )
            if tid in parsed_pcts:
                return False, f"Duplicate track `{tid}`. {usage}"
            try:
                pct = int(v_raw.strip().rstrip("%"))
            except ValueError:
                return False, usage
            if pct < 10 or pct > 100 or pct % 10 != 0:
                return False, usage
            parsed_pcts[tid] = pct

    if sum(parsed_pcts.values()) != 100:
        return False, f"Percentages must sum to 100 (got {sum(parsed_pcts.values())}). {usage}"

    profile_path = Path(repo_root) / "profile.yaml"
    if not profile_path.exists():
        return False, "profile.yaml not found."
    raw_prof = yaml.safe_load(profile_path.read_text(encoding="utf-8"))
    if not isinstance(raw_prof, dict) or raw_prof.get("schema_version", 1) < 2:
        return False, "profile.yaml must be schema_version 2 before running /split."

    new_mix = {tid: round(pct / 100.0, 2) for tid, pct in parsed_pcts.items()}
    raw_prof["track_mix"] = new_mix

    # Atomic write via temp file in same directory
    rendered = yaml.safe_dump(
        raw_prof, sort_keys=False, default_flow_style=False, allow_unicode=True
    )
    fd, tmp_name = tempfile.mkstemp(dir=str(profile_path.parent), prefix=".profile_", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(rendered)
        os.replace(tmp_name, profile_path)
    except Exception:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise

    parts = [f"{tid} {pct}%" for tid, pct in parsed_pcts.items()]
    if len(parts) == 1:
        summary_str = parts[0]
    elif len(parts) == 2:
        summary_str = f"{parts[0]} and {parts[1]}"
    else:
        summary_str = ", ".join(parts[:-1]) + f", and {parts[-1]}"
    return True, f"Track mix set to {summary_str}."
