"""Base protocols, normalized raw entry dataclass, and connector registry."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Protocol


class ConnectorConfigError(ValueError):
    """Raised when a source connector configuration mapping or selector is invalid."""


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
    work_mode_raw: str | None = None
    compensation_text: str | None = None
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
