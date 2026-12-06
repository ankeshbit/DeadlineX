"""Config-driven public JSON API connector with dot-path field mapping."""

from __future__ import annotations

import json
from typing import Any
from urllib.parse import urljoin

from app.ingestion.connectors.base import ConnectorConfigError, RawEntry, validate_max_items_config


def _extract_path(obj: Any, path: str | None) -> Any:
    if obj is None or not path:
        return None
    current: Any = obj
    for segment in path.split("."):
        seg = segment.strip()
        if not seg:
            return None
        if isinstance(current, dict):
            current = current.get(seg)
        elif isinstance(current, list) and seg.isdigit():
            idx = int(seg)
            current = current[idx] if 0 <= idx < len(current) else None
        else:
            return None
        if current is None:
            return None
    return current


def _as_text(value: Any) -> str | None:
    if value is None:
        return None
    if isinstance(value, str):
        cleaned = value.strip()
        return cleaned or None
    if isinstance(value, (int, float)):
        return str(value)
    return None


def _as_str_list(value: Any) -> list[str]:
    if isinstance(value, list):
        return [str(item).strip() for item in value if str(item).strip()]
    if isinstance(value, str) and value.strip():
        return [part.strip() for part in value.split(",") if part.strip()]
    return []


class JsonApiConnector:
    """Config-driven connector mapping public JSON arrays into RawEntry candidates."""

    connector_key = "json_api_generic"

    def validate_config(self, config: dict[str, Any]) -> None:
        validate_max_items_config(config, default=100)
        items_path = config.get("items_path")
        if items_path is not None and not isinstance(items_path, str):
            raise ConnectorConfigError("config.items_path must be a string path")

        fields = config.get("fields")
        if fields is None or not isinstance(fields, dict):
            raise ConnectorConfigError(
                "config.fields mapping dictionary is required for API sources"
            )

        if not isinstance(fields.get("title"), str) or not str(fields.get("title")).strip():
            raise ConnectorConfigError("config.fields.title mapping path is required")

        for key, path_val in fields.items():
            if path_val is not None and not isinstance(path_val, str):
                raise ConnectorConfigError(f"config.fields.{key} must be a string dot-path")

    def parse(
        self,
        *,
        body_text: str,
        base_url: str,
        config: dict[str, Any],
    ) -> list[RawEntry]:
        self.validate_config(config)
        try:
            payload = json.loads(body_text)
        except json.JSONDecodeError as exc:
            raise ConnectorConfigError(f"Malformed JSON API response: {exc}") from exc

        items_path = config.get("items_path")
        raw_items = _extract_path(payload, items_path) if items_path else payload
        if not isinstance(raw_items, list):
            raise ConnectorConfigError(
                f"Expected JSON list at items_path '{items_path or '$'}', "
                f"got {type(raw_items).__name__}"
            )

        fields: dict[str, str] = config["fields"]
        max_items = validate_max_items_config(config, default=100)
        results: list[RawEntry] = []

        for item in raw_items[:max_items]:
            if not isinstance(item, dict):
                continue

            raw_source_url = _as_text(_extract_path(item, fields.get("source_url"))) or _as_text(
                _extract_path(item, fields.get("url"))
            )
            resolved_source_url = urljoin(base_url, raw_source_url) if raw_source_url else base_url

            raw_apply_url = _as_text(_extract_path(item, fields.get("application_url")))
            resolved_apply_url = (
                urljoin(base_url, raw_apply_url) if raw_apply_url else resolved_source_url
            )

            external_id = (
                _as_text(_extract_path(item, fields.get("external_id"))) or resolved_source_url
            )

            results.append(
                RawEntry(
                    external_id=external_id,
                    source_url=resolved_source_url,
                    title=_as_text(_extract_path(item, fields.get("title"))),
                    raw_payload=json.dumps(item, ensure_ascii=False),
                    content_type="application/json",
                    organization=_as_text(_extract_path(item, fields.get("organization"))),
                    category=_as_text(_extract_path(item, fields.get("category"))),
                    description=_as_text(_extract_path(item, fields.get("description"))),
                    summary=_as_text(_extract_path(item, fields.get("summary"))),
                    deadline_raw=_as_text(
                        _extract_path(item, fields.get("deadline") or fields.get("deadline_raw"))
                    ),
                    published_at_raw=_as_text(
                        _extract_path(
                            item, fields.get("published_at") or fields.get("published_at_raw")
                        )
                    ),
                    eligibility_raw=_as_text(
                        _extract_path(
                            item, fields.get("eligibility") or fields.get("eligibility_raw")
                        )
                    ),
                    location=_as_text(_extract_path(item, fields.get("location"))),
                    work_mode_raw=_as_text(
                        _extract_path(item, fields.get("work_mode") or fields.get("work_mode_raw"))
                    ),
                    compensation_text=_as_text(
                        _extract_path(
                            item,
                            fields.get("compensation") or fields.get("compensation_text"),
                        )
                    ),
                    application_url=resolved_apply_url,
                    contact_info=_as_text(_extract_path(item, fields.get("contact_info"))),
                    skills_raw=_as_str_list(
                        _extract_path(item, fields.get("skills") or fields.get("skills_raw"))
                    ),
                )
            )

        return results
