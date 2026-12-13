"""Config-driven public JSON API connector with dot-path field mapping and filtering."""

from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from typing import Any
from urllib.parse import parse_qsl, urlencode, urljoin, urlsplit, urlunsplit

from app.ingestion.connectors.base import ConnectorConfigError, RawEntry, validate_max_items_config

_ALLOWED_DEFAULT_KEYS = frozenset({"organization", "category", "location", "work_mode", "country"})
_ALLOWED_TEMPLATE_FIELDS = frozenset({"source_url", "application_url", "external_id"})
_PAGE_PARAM_RE = re.compile(r"^[A-Za-z0-9_]{1,40}$")


def _extract_values(obj: Any, path: str | None) -> list[Any]:
    """Traverse dot-paths cleanly across dicts and nested object lists."""
    if obj is None or not path:
        return []
    current: list[Any] = [obj]
    for segment in path.split("."):
        seg = segment.strip()
        if not seg:
            return []
        next_vals: list[Any] = []
        for node in current:
            if isinstance(node, dict):
                val = node.get(seg)
                if val is not None:
                    next_vals.append(val)
            elif isinstance(node, list):
                if seg.isdigit():
                    idx = int(seg)
                    if 0 <= idx < len(node) and node[idx] is not None:
                        next_vals.append(node[idx])
                else:
                    for elem in node:
                        if isinstance(elem, dict):
                            val = elem.get(seg)
                            if val is not None:
                                next_vals.append(val)
        current = next_vals
        if not current:
            return []
    flattened: list[Any] = []
    for item in current:
        if isinstance(item, list):
            flattened.extend(x for x in item if x is not None)
        else:
            flattened.append(item)
    return flattened


def _extract_path(obj: Any, path: str | None) -> Any:
    """Resolve dot-path across dicts cleanly, preserving list values unless fanned out."""
    if obj is None or not path:
        return None
    current: Any = obj
    segments = [seg.strip() for seg in path.split(".")]
    for idx, seg in enumerate(segments):
        if not seg:
            return None
        if isinstance(current, dict):
            current = current.get(seg)
        elif isinstance(current, list):
            if seg.isdigit():
                pos = int(seg)
                current = current[pos] if 0 <= pos < len(current) else None
            else:
                remaining_path = ".".join(segments[idx:])
                collected = _extract_values(current, remaining_path)
                if not collected:
                    return None
                return collected[0] if len(collected) == 1 else collected
        else:
            return None
        if current is None:
            return None
    return current


def _as_text(value: Any, *, include_bool: bool = False) -> str | None:
    if value is None:
        return None
    if isinstance(value, bool):
        return ("true" if value else "false") if include_bool else None
    if isinstance(value, str):
        cleaned = value.strip()
        return cleaned or None
    if isinstance(value, (int, float)):
        return str(value)
    if isinstance(value, list):
        parts: list[str] = []
        seen: set[str] = set()
        for item in value:
            txt = _as_text(item, include_bool=include_bool)
            if txt and txt.lower() not in seen:
                seen.add(txt.lower())
                parts.append(txt)
        return ", ".join(parts) if parts else None
    return None


def _as_timestamp_text(value: Any) -> str | None:
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        # Interpret plausible UNIX timestamps (seconds >= 1e9, ms >= 1e12) into UTC ISO-8601.
        epoch = float(value)
        if epoch >= 1_000_000_000_000:
            epoch /= 1000.0
        if 946_684_800 <= epoch <= 4_102_444_800:
            return datetime.fromtimestamp(epoch, tz=timezone.utc).isoformat()
    return _as_text(value)


def _extract_field_text(
    obj: Any,
    path_spec: Any,
    *,
    as_timestamp: bool = False,
    value_map: dict[str, str] | None = None,
) -> str | None:
    if path_spec is None:
        return None
    include_bool = value_map is not None

    def _convert(raw: Any) -> str | None:
        txt = _as_timestamp_text(raw) if as_timestamp else _as_text(raw, include_bool=include_bool)
        if txt is not None and value_map:
            mapped = value_map.get(txt.lower()) or value_map.get(txt)
            return mapped or txt
        return txt

    if isinstance(path_spec, str):
        return _convert(_extract_path(obj, path_spec))
    if isinstance(path_spec, list):
        parts: list[str] = []
        for path in path_spec:
            val = _convert(_extract_path(obj, path))
            if val:
                parts.append(val)
        return "\n\n".join(parts) if parts else None
    return None


def _format_structured_compensation(item: dict[str, Any], fields: dict[str, Any]) -> str | None:
    direct = _extract_field_text(
        item, fields.get("compensation") or fields.get("compensation_text")
    )
    if direct:
        return direct
    min_raw = (
        _extract_path(item, fields.get("compensation_min"))
        if isinstance(fields.get("compensation_min"), str)
        else None
    )
    max_raw = (
        _extract_path(item, fields.get("compensation_max"))
        if isinstance(fields.get("compensation_max"), str)
        else None
    )
    if min_raw is None and max_raw is None:
        return None
    try:
        min_val = int(float(str(min_raw))) if min_raw not in (None, "", 0) else None
    except (TypeError, ValueError):
        min_val = None
    try:
        max_val = int(float(str(max_raw))) if max_raw not in (None, "", 0) else None
    except (TypeError, ValueError):
        max_val = None
    if min_val is None and max_val is None:
        return None
    curr_raw = _extract_field_text(item, fields.get("compensation_currency")) or ""
    symbol = (
        "₹"
        if ("rupee" in curr_raw.lower() or "inr" in curr_raw.lower() or "₹" in curr_raw)
        else ("$" if "usd" in curr_raw.lower() or "$" in curr_raw else "")
    )
    period_raw = (_extract_field_text(item, fields.get("compensation_period")) or "").lower()
    suffix = (
        "/month"
        if "month" in period_raw
        else ("/year" if "year" in period_raw or "annum" in period_raw else "")
    )
    if min_val and max_val and min_val != max_val:
        return f"{symbol}{min_val:,} - {symbol}{max_val:,}{suffix}"
    val = max_val or min_val
    return f"{symbol}{val:,}{suffix}" if val else None


def build_paginated_url(
    base_url: str,
    *,
    param: str,
    page: int,
    per_page_param: str | None = None,
    per_page: int | None = None,
) -> str:
    """Safely inject/update query pagination parameters on an already-validated HTTP(S) URL."""
    parts = urlsplit(base_url)
    params = dict(parse_qsl(parts.query, keep_blank_values=True))
    params[param] = str(page)
    if per_page_param and per_page is not None:
        params[per_page_param] = str(per_page)
    return urlunsplit((parts.scheme, parts.netloc, parts.path, urlencode(params), parts.fragment))


def _as_str_list(value: Any) -> list[str]:
    if isinstance(value, list):
        items: list[str] = []
        for item in value:
            if isinstance(item, dict):
                continue
            txt = str(item).strip()
            if txt:
                items.append(txt)
        return items
    if isinstance(value, str) and value.strip():
        return [part.strip() for part in value.split(",") if part.strip()]
    return []


def _compile_filter_rules(raw_rules: Any, *, rule_kind: str) -> list[tuple[str, re.Pattern[str]]]:
    if raw_rules is None:
        return []
    if not isinstance(raw_rules, list) or len(raw_rules) > 20:
        raise ConnectorConfigError(
            f"config.filters.{rule_kind} must be a list of at most 20 filter rules"
        )
    compiled: list[tuple[str, re.Pattern[str]]] = []
    for idx, rule in enumerate(raw_rules):
        if not isinstance(rule, dict):
            raise ConnectorConfigError(f"config.filters.{rule_kind}[{idx}] must be an object")
        field = rule.get("field")
        pattern = rule.get("regex")
        if not isinstance(field, str) or not field.strip():
            raise ConnectorConfigError(
                f"config.filters.{rule_kind}[{idx}].field must be a non-empty string"
            )
        if not isinstance(pattern, str) or not pattern.strip() or len(pattern) > 250:
            raise ConnectorConfigError(
                f"config.filters.{rule_kind}[{idx}].regex must be 1..250 characters"
            )
        try:
            regex_obj = re.compile(pattern, re.IGNORECASE)
        except re.error as exc:
            raise ConnectorConfigError(
                f"Invalid regex in config.filters.{rule_kind}[{idx}]: {exc}"
            ) from exc
        compiled.append((field.strip(), regex_obj))
    return compiled


def _item_matches_filters(
    item: dict[str, Any],
    *,
    match_mode: str,
    includes: list[tuple[str, re.Pattern[str]]],
    excludes: list[tuple[str, re.Pattern[str]]],
) -> bool:
    for field, pattern in excludes:
        val = _as_text(_extract_path(item, field)) or ""
        if pattern.search(val):
            return False

    if not includes:
        return True

    results = [
        bool(pattern.search(_as_text(_extract_path(item, field)) or ""))
        for field, pattern in includes
    ]
    return all(results) if match_mode == "all" else any(results)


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
            if path_val is None:
                continue
            if isinstance(path_val, str):
                continue
            if (
                isinstance(path_val, list)
                and 0 < len(path_val) <= 10
                and all(isinstance(p, str) and p.strip() for p in path_val)
            ):
                continue
            raise ConnectorConfigError(
                f"config.fields.{key} must be a string dot-path or list of non-empty dot-paths"
            )

        defaults = config.get("defaults")
        if defaults is not None:
            if not isinstance(defaults, dict):
                raise ConnectorConfigError("config.defaults must be an object")
            for k, v in defaults.items():
                if k not in _ALLOWED_DEFAULT_KEYS:
                    raise ConnectorConfigError(f"Unsupported key in config.defaults: {k}")
                if v is not None and not isinstance(v, str):
                    raise ConnectorConfigError(f"config.defaults.{k} must be a string")

        filters = config.get("filters")
        if filters is not None:
            if not isinstance(filters, dict):
                raise ConnectorConfigError("config.filters must be an object")
            match_mode = filters.get("match", "any")
            if match_mode not in {"any", "all"}:
                raise ConnectorConfigError("config.filters.match must be 'any' or 'all'")
            _compile_filter_rules(filters.get("include_patterns"), rule_kind="include_patterns")
            _compile_filter_rules(filters.get("exclude_patterns"), rule_kind="exclude_patterns")

        url_templates = config.get("url_templates")
        if url_templates is not None:
            if not isinstance(url_templates, dict):
                raise ConnectorConfigError("config.url_templates must be an object")
            for k, tmpl in url_templates.items():
                if k not in _ALLOWED_TEMPLATE_FIELDS:
                    raise ConnectorConfigError(f"Unsupported key in config.url_templates: {k}")
                if not isinstance(tmpl, str) or "{value}" not in tmpl:
                    raise ConnectorConfigError(
                        f"config.url_templates.{k} must be a template string containing '{{value}}'"
                    )
                if k in {"source_url", "application_url"} and not tmpl.lower().startswith(
                    ("http://", "https://")
                ):
                    raise ConnectorConfigError(
                        f"config.url_templates.{k} must start with http:// or https://"
                    )

        value_maps = config.get("value_maps")
        if value_maps is not None:
            if not isinstance(value_maps, dict):
                raise ConnectorConfigError("config.value_maps must be an object")
            for k, mapping in value_maps.items():
                if not isinstance(mapping, dict) or not all(
                    isinstance(mk, str) and isinstance(mv, str) for mk, mv in mapping.items()
                ):
                    raise ConnectorConfigError(
                        f"config.value_maps.{k} must be a string-to-string mapping"
                    )

        pagination = config.get("pagination")
        if pagination is not None:
            if not isinstance(pagination, dict):
                raise ConnectorConfigError("config.pagination must be an object")
            param = pagination.get("param", "page")
            if not isinstance(param, str) or not _PAGE_PARAM_RE.match(param):
                raise ConnectorConfigError(
                    "config.pagination.param must be alphanumeric/underscore (1..40 chars)"
                )
            start = pagination.get("start", 1)
            if isinstance(start, bool) or not isinstance(start, int) or start < 1 or start > 50:
                raise ConnectorConfigError(
                    "config.pagination.start must be an integer between 1 and 50"
                )
            max_pages = pagination.get("max_pages", 1)
            if (
                isinstance(max_pages, bool)
                or not isinstance(max_pages, int)
                or max_pages < 1
                or max_pages > 5
            ):
                raise ConnectorConfigError(
                    "config.pagination.max_pages must be an integer between 1 and 5"
                )
            per_page_param = pagination.get("per_page_param")
            if per_page_param is not None and (
                not isinstance(per_page_param, str) or not _PAGE_PARAM_RE.match(per_page_param)
            ):
                raise ConnectorConfigError(
                    "config.pagination.per_page_param must be alphanumeric/underscore"
                )
            per_page = pagination.get("per_page")
            if per_page is not None and (
                isinstance(per_page, bool)
                or not isinstance(per_page, int)
                or per_page < 1
                or per_page > 100
            ):
                raise ConnectorConfigError(
                    "config.pagination.per_page must be an integer between 1 and 100"
                )

    def inspect_raw_items_count(self, *, body_text: str, config: dict[str, Any]) -> int:
        """Return total unfiltered items in a JSON page to detect pagination exhaustion cleanly."""
        try:
            payload = json.loads(body_text)
        except json.JSONDecodeError:
            return 0
        items_path = config.get("items_path")
        raw_items = _extract_path(payload, items_path) if items_path else payload
        return len(raw_items) if isinstance(raw_items, list) else 0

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

        fields: dict[str, Any] = config["fields"]
        defaults: dict[str, Any] = config.get("defaults") or {}
        url_templates: dict[str, str] = config.get("url_templates") or {}
        value_maps: dict[str, dict[str, str]] = config.get("value_maps") or {}
        filters_cfg: dict[str, Any] = config.get("filters") or {}
        match_mode = str(filters_cfg.get("match", "any"))
        includes = _compile_filter_rules(
            filters_cfg.get("include_patterns"), rule_kind="include_patterns"
        )
        excludes = _compile_filter_rules(
            filters_cfg.get("exclude_patterns"), rule_kind="exclude_patterns"
        )

        max_items = validate_max_items_config(config, default=100)
        results: list[RawEntry] = []

        for item in raw_items:
            if len(results) >= max_items:
                break
            if not isinstance(item, dict):
                continue
            if not _item_matches_filters(
                item, match_mode=match_mode, includes=includes, excludes=excludes
            ):
                continue

            raw_source_val = _extract_field_text(item, fields.get("source_url")) or (
                _extract_field_text(item, fields.get("url"))
            )
            if raw_source_val and "source_url" in url_templates:
                resolved_source_url = url_templates["source_url"].replace(
                    "{value}", raw_source_val.lstrip("/")
                )
            else:
                resolved_source_url = (
                    urljoin(base_url, raw_source_val) if raw_source_val else base_url
                )

            raw_apply_val = _extract_field_text(item, fields.get("application_url"))
            if raw_apply_val and "application_url" in url_templates:
                resolved_apply_url = url_templates["application_url"].replace(
                    "{value}", raw_apply_val.lstrip("/")
                )
            elif raw_apply_val:
                resolved_apply_url = urljoin(base_url, raw_apply_val)
            else:
                resolved_apply_url = resolved_source_url

            raw_ext_id = _extract_field_text(item, fields.get("external_id"))
            if raw_ext_id and "external_id" in url_templates:
                external_id = url_templates["external_id"].replace("{value}", raw_ext_id)
            else:
                external_id = raw_ext_id or resolved_source_url

            results.append(
                RawEntry(
                    external_id=external_id,
                    source_url=resolved_source_url,
                    title=_extract_field_text(item, fields.get("title")),
                    raw_payload=json.dumps(item, ensure_ascii=False),
                    content_type="application/json",
                    organization=(
                        _extract_field_text(item, fields.get("organization"))
                        or _as_text(defaults.get("organization"))
                    ),
                    category=(
                        _extract_field_text(
                            item,
                            fields.get("category"),
                            value_map=value_maps.get("category"),
                        )
                        or _as_text(defaults.get("category"))
                    ),
                    description=_extract_field_text(item, fields.get("description")),
                    summary=_extract_field_text(item, fields.get("summary")),
                    deadline_raw=_extract_field_text(
                        item,
                        fields.get("deadline") or fields.get("deadline_raw"),
                        as_timestamp=True,
                    ),
                    published_at_raw=_extract_field_text(
                        item,
                        fields.get("published_at") or fields.get("published_at_raw"),
                        as_timestamp=True,
                    ),
                    eligibility_raw=_extract_field_text(
                        item, fields.get("eligibility") or fields.get("eligibility_raw")
                    ),
                    location=(
                        _extract_field_text(item, fields.get("location"))
                        or _as_text(defaults.get("location"))
                    ),
                    country_raw=(
                        _extract_field_text(item, fields.get("country"))
                        or _as_text(defaults.get("country"))
                    ),
                    state_raw=_extract_field_text(item, fields.get("state")),
                    city_raw=_extract_field_text(item, fields.get("city")),
                    work_mode_raw=(
                        _extract_field_text(
                            item,
                            fields.get("work_mode") or fields.get("work_mode_raw"),
                            value_map=value_maps.get("work_mode"),
                        )
                        or _as_text(defaults.get("work_mode"))
                    ),
                    compensation_text=_format_structured_compensation(item, fields),
                    event_starts_at_raw=_extract_field_text(
                        item, fields.get("event_starts_at"), as_timestamp=True
                    ),
                    event_ends_at_raw=_extract_field_text(
                        item, fields.get("event_ends_at"), as_timestamp=True
                    ),
                    application_url=resolved_apply_url,
                    contact_info=_extract_field_text(item, fields.get("contact_info")),
                    skills_raw=_as_str_list(
                        _extract_values(
                            item,
                            fields.get("skills")
                            if isinstance(fields.get("skills"), str)
                            else (
                                fields.get("skills_raw")
                                if isinstance(fields.get("skills_raw"), str)
                                else None
                            ),
                        )
                    ),
                )
            )

        return results
