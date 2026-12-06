"""Connector registry for public RSS, JSON API, and HTML opportunity sources."""

from app.ingestion.connectors.base import (
    ConnectorConfigError,
    RawEntry,
    SourceConnector,
    get_connector,
)

__all__ = [
    "ConnectorConfigError",
    "RawEntry",
    "SourceConnector",
    "get_connector",
]
