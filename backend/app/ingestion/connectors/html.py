"""Config-driven public HTML selector connector powered by BeautifulSoup."""

from __future__ import annotations

import json
from typing import Any
from urllib.parse import urljoin

from bs4 import BeautifulSoup, Tag

from app.ingestion.connectors.base import ConnectorConfigError, RawEntry, validate_max_items_config


def _select_text(root: Tag, selector: str | None) -> str | None:
    if not selector:
        return None
    node = root.select_one(selector)
    if node is None:
        return None
    text = " ".join(node.get_text(" ", strip=True).split())
    return text or None


def _select_href(root: Tag, selector: str | None, *, base_url: str) -> str | None:
    if not selector:
        return None
    node = root.select_one(selector)
    if node is None:
        return None
    href = node.get("href")
    if isinstance(href, str) and href.strip():
        return urljoin(base_url, href.strip())
    return None


class HtmlSelectorConnector:
    """Config-driven CSS-selector extractor for permitted public HTML listing pages."""

    connector_key = "html_selector"

    def validate_config(self, config: dict[str, Any]) -> None:
        validate_max_items_config(config, default=50)
        selectors = config.get("selectors")
        if not isinstance(selectors, dict):
            raise ConnectorConfigError(
                "config.selectors mapping dictionary is required for HTML sources"
            )

        for required in ("item", "title"):
            val = selectors.get(required)
            if not isinstance(val, str) or not val.strip():
                raise ConnectorConfigError(f"config.selectors.{required} CSS selector is required")

        for key, sel in selectors.items():
            if sel is not None and (not isinstance(sel, str) or not sel.strip()):
                raise ConnectorConfigError(f"config.selectors.{key} must be a non-empty string")

    def parse(
        self,
        *,
        body_text: str,
        base_url: str,
        config: dict[str, Any],
    ) -> list[RawEntry]:
        self.validate_config(config)
        if not body_text or not body_text.strip():
            raise ConnectorConfigError("Empty HTML document")

        soup = BeautifulSoup(body_text, "html.parser")
        for noisy in soup(["script", "style", "noscript"]):
            noisy.decompose()

        selectors: dict[str, str] = config["selectors"]
        item_nodes = soup.select(selectors["item"])
        max_items = validate_max_items_config(config, default=50)
        results: list[RawEntry] = []

        for node in item_nodes[:max_items]:
            title = _select_text(node, selectors.get("title"))
            source_href = _select_href(
                node, selectors.get("link") or selectors.get("source_url"), base_url=base_url
            )
            resolved_source = source_href or base_url
            apply_href = _select_href(node, selectors.get("application_url"), base_url=base_url)
            resolved_apply = apply_href or resolved_source

            organization = _select_text(node, selectors.get("organization"))
            description = _select_text(node, selectors.get("description"))
            summary = _select_text(node, selectors.get("summary"))
            deadline_raw = _select_text(node, selectors.get("deadline"))
            eligibility_raw = _select_text(node, selectors.get("eligibility"))
            location = _select_text(node, selectors.get("location"))
            work_mode_raw = _select_text(node, selectors.get("work_mode"))
            compensation = _select_text(node, selectors.get("compensation"))
            category = _select_text(node, selectors.get("category"))
            contact = _select_text(node, selectors.get("contact_info"))

            skills_raw: list[str] = []
            if selectors.get("skills"):
                for tag in node.select(selectors["skills"]):
                    skill_text = " ".join(tag.get_text(" ", strip=True).split())
                    if skill_text:
                        skills_raw.append(skill_text)

            external_id = (
                source_href
                or (node.get("data-id") if isinstance(node.get("data-id"), str) else None)
                or resolved_source
            )
            snapshot = {
                "title": title,
                "organization": organization,
                "source_url": resolved_source,
                "application_url": resolved_apply,
                "deadline": deadline_raw,
                "location": location,
                "text": " ".join(node.get_text(" ", strip=True).split())[:2000],
            }

            results.append(
                RawEntry(
                    external_id=str(external_id) if external_id else None,
                    source_url=resolved_source,
                    title=title,
                    raw_payload=json.dumps(snapshot, ensure_ascii=False),
                    content_type="text/html",
                    organization=organization,
                    category=category,
                    description=description,
                    summary=summary,
                    deadline_raw=deadline_raw,
                    eligibility_raw=eligibility_raw,
                    location=location,
                    work_mode_raw=work_mode_raw,
                    compensation_text=compensation,
                    application_url=resolved_apply,
                    contact_info=contact,
                    skills_raw=skills_raw,
                )
            )

        return results
