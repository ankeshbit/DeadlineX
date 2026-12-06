"""Automated router security scanner tests enforcing explicit auth policies."""

from collections.abc import Callable, Iterator
from typing import Annotated, Any

from fastapi import APIRouter, Depends, FastAPI
from fastapi.routing import APIRoute

from app.core.config import Settings
from app.core.security import (
    allow_public,
    get_current_user,
    get_optional_current_user,
    require_admin,
    require_firebase_claims,
    require_verified,
)
from app.main import create_app

# Framework-generated documentation/schema routes created by FastAPI itself.
FRAMEWORK_ROUTE_PATHS = frozenset({"/openapi.json", "/docs", "/docs/oauth2-redirect", "/redoc"})

APPROVED_SECURITY_DEPS: frozenset[Callable[..., Any]] = frozenset(
    {
        get_current_user,
        get_optional_current_user,
        require_verified,
        require_admin,
        allow_public,
    }
)

# Bootstrap token-only routes allowed to use require_firebase_claims before a DB user exists.
BOOTSTRAP_TOKEN_ONLY_ROUTES: frozenset[tuple[str, str]] = frozenset({("POST", "/v1/auth/sync")})


def _iter_effective_api_routes(app: FastAPI) -> Iterator[Any]:
    """Yield every APIRoute and FastAPI _EffectiveRouteContext across included routers."""
    for route in app.routes:
        if isinstance(route, APIRoute):
            yield route
        elif hasattr(route, "effective_route_contexts"):
            yield from route.effective_route_contexts()


def _collect_dependency_calls(dependant: Any) -> set[Callable[..., Any]]:
    calls: set[Callable[..., Any]] = set()
    for dep in getattr(dependant, "dependencies", []):
        if dep.call is not None:
            calls.add(dep.call)
        calls.update(_collect_dependency_calls(dep))
    return calls


def find_unprotected_routes(app: FastAPI) -> list[str]:
    """Return any registered API route missing an explicit approved security dependency."""
    violations: list[str] = []
    for route in _iter_effective_api_routes(app):
        path = getattr(route, "path", None)
        if not isinstance(path, str) or path in FRAMEWORK_ROUTE_PATHS:
            continue

        methods_set = getattr(route, "methods", None) or set()
        calls = _collect_dependency_calls(route.dependant)
        if calls & APPROVED_SECURITY_DEPS:
            continue

        is_bootstrap_allowed = any(
            (method, path) in BOOTSTRAP_TOKEN_ONLY_ROUTES for method in methods_set
        )
        if is_bootstrap_allowed and require_firebase_claims in calls:
            continue

        methods = ",".join(sorted(methods_set))
        violations.append(f"{methods} {path}")
    return violations


def test_all_registered_routes_declare_security_policy() -> None:
    app = create_app(Settings(app_env="test"))
    assert find_unprotected_routes(app) == []


def test_scanner_detects_direct_and_router_routes_missing_security_dependency() -> None:
    app = FastAPI()

    @app.get("/v1/protected", dependencies=[Depends(get_current_user)])
    def protected() -> dict[str, str]:
        return {"ok": "yes"}

    @app.get("/v1/accidental-open")
    def accidental_open() -> dict[str, str]:
        return {"leak": "oops"}

    sub_router = APIRouter(prefix="/v1/sub")

    @sub_router.post("/missing")
    def sub_missing() -> dict[str, str]:
        return {"leak": "sub"}

    app.include_router(sub_router)

    assert find_unprotected_routes(app) == [
        "GET /v1/accidental-open",
        "POST /v1/sub/missing",
    ]


def test_route_security_assignments_match_architecture() -> None:
    app = create_app(Settings(app_env="test"))
    route_deps: dict[tuple[str, str], set[Callable[..., Any]]] = {}
    for route in _iter_effective_api_routes(app):
        path = getattr(route, "path", None)
        if not isinstance(path, str) or path in FRAMEWORK_ROUTE_PATHS:
            continue
        calls = _collect_dependency_calls(route.dependant)
        for method in getattr(route, "methods", set()):
            route_deps[(method, path)] = calls

    assert allow_public in route_deps[("GET", "/healthz")]
    assert allow_public in route_deps[("GET", "/readyz")]
    assert allow_public in route_deps[("GET", "/v1/categories")]
    assert allow_public in route_deps[("GET", "/v1/filters/meta")]
    assert require_firebase_claims in route_deps[("POST", "/v1/auth/sync")]
    assert get_current_user in route_deps[("GET", "/v1/me")]
    assert get_current_user in route_deps[("GET", "/v1/me/export")]
    assert get_current_user in route_deps[("DELETE", "/v1/me")]
    assert get_current_user in route_deps[("GET", "/v1/me/profile")]
    assert get_current_user in route_deps[("PATCH", "/v1/me/profile")]
    assert get_current_user in route_deps[("GET", "/v1/me/onboarding")]
    assert get_current_user in route_deps[("PUT", "/v1/me/skills")]
    assert get_current_user in route_deps[("DELETE", "/v1/me/skills/{skill_id}")]
    assert get_current_user in route_deps[("GET", "/v1/me/settings")]
    assert get_current_user in route_deps[("PATCH", "/v1/me/settings")]
    assert get_current_user in route_deps[("GET", "/v1/skills")]
    assert get_optional_current_user in route_deps[("GET", "/v1/opportunities")]
    assert get_optional_current_user in route_deps[("GET", "/v1/opportunities/{opportunity_id}")]
    assert get_current_user in route_deps[("GET", "/v1/me/matches")]
    assert get_current_user in route_deps[("POST", "/v1/me/matches/refresh")]
    assert get_current_user in route_deps[("GET", "/v1/me/matches/{opportunity_id}")]
    assert get_current_user in route_deps[("GET", "/v1/opportunities/{opportunity_id}/match")]
    assert get_current_user in route_deps[("POST", "/v1/me/saved-opportunities/{opportunity_id}")]
    assert get_current_user in route_deps[("DELETE", "/v1/me/saved-opportunities/{opportunity_id}")]
    assert get_current_user in route_deps[("GET", "/v1/me/saved-opportunities")]
    assert get_current_user in route_deps[("PUT", "/v1/me/saved/{opportunity_id}")]
    assert get_current_user in route_deps[("DELETE", "/v1/me/saved/{opportunity_id}")]
    assert get_current_user in route_deps[("GET", "/v1/me/saved")]
    assert get_current_user in route_deps[("GET", "/v1/me/tracker-summary")]
    assert get_current_user in route_deps[("POST", "/v1/me/applications")]
    assert get_current_user in route_deps[("GET", "/v1/me/applications")]
    assert get_current_user in route_deps[("GET", "/v1/me/applications/{application_id}")]
    assert get_current_user in route_deps[("PATCH", "/v1/me/applications/{application_id}")]
    assert get_current_user in route_deps[("DELETE", "/v1/me/applications/{application_id}")]
    assert require_admin in route_deps[("GET", "/v1/admin/opportunities")]
    assert require_admin in route_deps[("GET", "/v1/admin/opportunities/{opportunity_id}")]
    assert require_admin in route_deps[("POST", "/v1/admin/opportunities")]
    assert require_admin in route_deps[("PATCH", "/v1/admin/opportunities/{opportunity_id}")]
    assert require_admin in route_deps[("POST", "/v1/admin/opportunities/{opportunity_id}/approve")]
    assert require_admin in route_deps[("POST", "/v1/admin/opportunities/{opportunity_id}/reject")]
    assert require_verified in route_deps[("POST", "/v1/opportunities/{opportunity_id}/reports")]
    assert require_verified in route_deps[("POST", "/v1/opportunities/{opportunity_id}/report")]
    assert get_current_user in route_deps[("GET", "/v1/me/reports")]
    assert require_admin in route_deps[("GET", "/v1/admin/reports/summary")]
    assert require_admin in route_deps[("GET", "/v1/admin/reports")]
    assert require_admin in route_deps[("GET", "/v1/admin/reports/{report_id}")]
    assert require_admin in route_deps[("PATCH", "/v1/admin/reports/{report_id}/status")]
    assert require_admin in route_deps[("POST", "/v1/admin/reports/{report_id}/resolve")]
    assert require_admin in route_deps[("POST", "/v1/admin/reports/{report_id}/dismiss")]
    assert require_admin in route_deps[("GET", "/v1/admin/audit-logs")]
    assert require_admin in route_deps[("GET", "/v1/admin/audit-logs/{audit_id}")]
    assert require_admin in route_deps[("GET", "/v1/admin/analytics/overview")]


def test_require_firebase_claims_cannot_be_used_on_arbitrary_routes() -> None:
    app = FastAPI()

    @app.get("/v1/bad-bootstrap-use")
    def bad_route(
        _claims: Annotated[object, Depends(require_firebase_claims)],
    ) -> dict[str, str]:
        return {"ok": "no"}

    assert find_unprotected_routes(app) == ["GET /v1/bad-bootstrap-use"]
