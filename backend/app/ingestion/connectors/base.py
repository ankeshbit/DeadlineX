"""Base protocols, normalized raw entry dataclass, and connector registry."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Protocol


class ConnectorConfigError(ValueError):
    """Raised when a source connector configuration mapping or selector is invalid."""


def validate_max_items_config(config: dict[str, Any], *, default: int = 50) -> int:
    """Validate optional config.max_items as a strict integer in [1, 200]."""
    raw = config.get("max_items")
    if raw is None:
        return default
    if isinstance(raw, bool) or not isinstance(raw, int) or raw < 1 or raw > 200:
        raise ConnectorConfigError("config.max_items must be an integer between 1 and 200")
    return int(raw)


@dataclass(frozen=True, slots=True)
class RawEntry:
    """Intermediate unnormalized entry emitted by a source connector."""

    external_id: str | None
    source_url: str
    title: str | None
    raw_payload: str
    content_type: str | None = None
    organization: str | None = None
    category: str | None = None
    description: str | None = None
    summary: str | None = None
    deadline_raw: str | None = None
    published_at_raw: str | None = None
    eligibility_raw: str | None = None
    location: str | None = None
    country_raw: str | None = None
    state_raw: str | None = None
    city_raw: str | None = None
    work_mode_raw: str | None = None
    compensation_text: str | None = None
    event_starts_at_raw: str | None = None
    event_ends_at_raw: str | None = None
    application_url: str | None = None
    contact_info: str | None = None
    skills_raw: list[str] = field(default_factory=list)
    extra: dict[str, Any] = field(default_factory=dict)


class SourceConnector(Protocol):
    """Protocol implemented by deterministic source connectors."""

    connector_key: str

    def validate_config(self, config: dict[str, Any]) -> None:
        """Raise ConnectorConfigError if source config is invalid."""
        ...

    def parse(
        self,
        *,
        body_text: str,
        base_url: str,
        config: dict[str, Any],
    ) -> list[RawEntry]:
        """Parse fetched response payload into zero or more RawEntry candidates."""
        ...


def get_connector(connector_key: str) -> SourceConnector:
    """Return a registered connector instance for connector_key."""
    from app.ingestion.connectors.api import JsonApiConnector
    from app.ingestion.connectors.html import HtmlSelectorConnector
    from app.ingestion.connectors.rss import RssConnector

    registry: dict[str, SourceConnector] = {
        "rss_generic": RssConnector(),
        "json_api_generic": JsonApiConnector(),
        "html_selector": HtmlSelectorConnector(),
    }
    connector = registry.get(connector_key.strip())
    if connector is None:
        raise ConnectorConfigError(f"Unsupported connector_key: {connector_key}")
    return connector
