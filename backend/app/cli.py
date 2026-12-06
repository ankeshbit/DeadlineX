"""Operational CLI commands for DeadlineX (not exposed over HTTP)."""

import argparse
import sys
from collections.abc import Sequence

from app import models as _models  # noqa: F401 - register all ORM mappers for CLI runs
from app.core.config import Settings, get_settings
from app.core.db import session_scope
from app.db.demo_seed import seed_demo_data
from app.modules.users.repository import get_by_email, set_role


def promote_admin(email: str, *, settings: Settings | None = None) -> tuple[bool, str]:
    """Promote an existing active user to admin role by email (idempotent).

    Returns (success, message).
    """
    normalized_email = email.strip()
    if not normalized_email:
        return False, "Email address must not be empty."

    resolved_settings = settings or get_settings()
    with session_scope(resolved_settings) as session:
        user = get_by_email(session, email=normalized_email)
        if user is None:
            return False, f"No user found with email: {normalized_email}"
        if user.status != "active":
            return False, f"Cannot promote user with status '{user.status}': {normalized_email}"
        if user.role == "admin":
            return True, f"User is already an admin: {user.email}"

        set_role(session, user=user, role="admin")
        return True, f"Promoted user to admin: {user.email}"


def build_parser() -> argparse.ArgumentParser:
    """Construct the CLI argument parser."""
    parser = argparse.ArgumentParser(prog="python -m app.cli", description="DeadlineX admin CLI")
    subparsers = parser.add_subparsers(dest="command", required=True)

    promote_parser = subparsers.add_parser(
        "promote-admin",
        help="Promote an existing user to administrator role by email",
    )
    promote_parser.add_argument("email", help="Email address of an existing synced user")

    subparsers.add_parser(
        "demo-seed",
        help="Seed idempotent fictional demo opportunities, sources, and submissions (local only)",
    )
    return parser


def main(argv: Sequence[str] | None = None, *, settings: Settings | None = None) -> int:
    """CLI entrypoint returning process exit code."""
    parser = build_parser()
    args = parser.parse_args(list(argv) if argv is not None else None)

    if args.command == "promote-admin":
        ok, message = promote_admin(args.email, settings=settings)
        stream = sys.stdout if ok else sys.stderr
        print(message, file=stream)
        return 0 if ok else 1

    if args.command == "demo-seed":
        try:
            counts = seed_demo_data(settings=settings)
        except RuntimeError as exc:
            print(str(exc), file=sys.stderr)
            return 1
        print(
            f"Demo seed complete: {counts['opportunities_added']} opportunities, "
            f"{counts['sources_added']} sources, {counts['submissions_added']} submissions added.",
            file=sys.stdout,
        )
        return 0

    parser.print_help(sys.stderr)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
