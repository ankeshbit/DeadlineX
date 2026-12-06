"""Generic RSS / Atom connector powered by feedparser."""

from __future__ import annotations

import json
from typing import Any
from urllib.parse import urljoin

import feedparser

from app.ingestion.connectors.base import ConnectorConfigError, RawEntry


def _coerce_str(value: object) -> str | None:
    if isinstance(value, str):
        cleaned = value.strip()
        return cleaned or None
    return None


class RssConnector:
    """Parses valid RSS 2.0 / Atom feeds into RawEntry items."""

    connector_key = "rss_generic"

    def validate_config(self, config: dict[str, Any]) -> None:
        max_items = config.get("max_items")
        if max_items is not None and (
            not isinstance(max_items, int) or max_items < 1 or max_items > 200
        ):
            raise ConnectorConfigError("config.max_items must be an integer between 1 and 200")

    def parse(
        self,
        *,
        body_text: str,
        base_url: str,
        config: dict[str, Any],
    ) -> list[RawEntry]:
        self.validate_config(config)
        if not body_text or not body_text.strip():
            raise ConnectorConfigError("Empty RSS feed response")

        parsed = feedparser.parse(body_text)
        entries = list(getattr(parsed, "entries", []) or [])
        if getattr(parsed, "bozo", False) and not entries:
            bozo_exc = getattr(parsed, "bozo_exception", None)
            raise ConnectorConfigError(f"Malformed RSS/Atom XML: {bozo_exc}")

        max_items = int(config.get("max_items", 50))
        default_org = _coerce_str(config.get("default_organization"))
        results: list[RawEntry] = []

        for entry in entries[:max_items]:
            raw_link = _coerce_str(entry.get("link"))
            resolved_url = urljoin(base_url, raw_link) if raw_link else base_url
            entry_id = (
                _coerce_str(entry.get("id")) or _coerce_str(entry.get("guid")) or resolved_url
            )

            description = None
            content_list = entry.get("content")
            if isinstance(content_list, list) and content_list:
                first_content = content_list[0]
                if isinstance(first_content, dict):
                    description = _coerce_str(first_content.get("value"))
            if description is None:
                description = _coerce_str(entry.get("description")) or _coerce_str(
                    entry.get("summary")
                )

            tags_raw: list[str] = []
            category_candidate: str | None = None
            raw_tags = entry.get("tags")
            if isinstance(raw_tags, list):
                for tag_item in raw_tags:
                    if isinstance(tag_item, dict):
                        term = _coerce_str(tag_item.get("term")) or _coerce_str(
                            tag_item.get("label")
                        )
                        if term:
                            tags_raw.append(term)
                            if category_candidate is None:
                                category_candidate = term

            org_candidate = (
                _coerce_str(entry.get("author"))
                or _coerce_str(
                    entry.get("source", {}).get("title")
                    if isinstance(entry.get("source"), dict)
                    else None
                )
                or default_org
            )
            pub_raw = _coerce_str(entry.get("published")) or _coerce_str(entry.get("updated"))
            deadline_raw = _coerce_str(entry.get("deadline"))

            snapshot = {
                "id": entry_id,
                "title": _coerce_str(entry.get("title")),
                "link": raw_link,
                "published": pub_raw,
                "author": org_candidate,
                "summary": _coerce_str(entry.get("summary")),
                "description": description,
                "tags": tags_raw,
            }

            results.append(
                RawEntry(
                    external_id=entry_id,
                    source_url=resolved_url,
                    title=_coerce_str(entry.get("title")),
                    raw_payload=json.dumps(snapshot, ensure_ascii=False),
                    content_type="application/rss+xml",
                    organization=org_candidate,
                    category=category_candidate,
                    description=description,
                    summary=_coerce_str(entry.get("summary")),
                    deadline_raw=deadline_raw,
                    published_at_raw=pub_raw,
                    application_url=resolved_url,
                    skills_raw=tags_raw,
                )
            )

        return results
