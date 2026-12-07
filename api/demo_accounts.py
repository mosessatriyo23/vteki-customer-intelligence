from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Mapping

from sqlalchemy import select
from sqlalchemy.orm import Session

from api.database import SessionLocal
from api.models import Role, User
from api.security import hash_password

MIN_PASSWORD_LENGTH = 12


@dataclass(frozen=True)
class DemoAccountSpec:
    key: str
    email_env: str
    password_env: str
    default_email: str
    role_name: str


DEMO_ACCOUNT_SPECS: tuple[DemoAccountSpec, ...] = (
    DemoAccountSpec(
        key="author",
        email_env="DEMO_AUTHOR_EMAIL",
        password_env="DEMO_AUTHOR_PASSWORD",
        default_email="moses.author.demo@example.com",
        role_name="analyst",
    ),
    DemoAccountSpec(
        key="reviewer",
        email_env="DEMO_REVIEWER_EMAIL",
        password_env="DEMO_REVIEWER_PASSWORD",
        default_email="moses.reviewer.demo@example.com",
        role_name="analyst",
    ),
    DemoAccountSpec(
        key="decider",
        email_env="DEMO_ADMIN_EMAIL",
        password_env="DEMO_ADMIN_PASSWORD",
        default_email="decider.demo@example.com",
        role_name="admin",
    ),
    DemoAccountSpec(
        key="operator",
        email_env="DEMO_OPERATOR_EMAIL",
        password_env="DEMO_OPERATOR_PASSWORD",
        default_email="operator.demo@example.com",
        role_name="operator",
    ),
    DemoAccountSpec(
        key="campaign_manager",
        email_env="DEMO_CAMPAIGN_MANAGER_EMAIL",
        password_env="DEMO_CAMPAIGN_MANAGER_PASSWORD",
        default_email="campaign.demo@example.com",
        role_name="campaign_manager",
    ),
)


def provision_demo_accounts(
    session: Session,
    env: Mapping[str, str] | None = None,
) -> list[dict[str, str]]:
    """Idempotently create missing demo accounts (Author, Reviewer, Decider).

    Existing accounts are never overwritten or duplicated. Passwords are read
    from environment variables and never hardcoded or logged.
    """
    source_env = os.environ if env is None else env
    resolved: list[tuple[DemoAccountSpec, str, str]] = []
    seen_emails: set[str] = set()

    for spec in DEMO_ACCOUNT_SPECS:
        email = source_env.get(spec.email_env, spec.default_email).strip().lower()
        if not email or "@" not in email:
            raise ValueError(f"Invalid email for {spec.email_env}")
        if email in seen_emails:
            raise ValueError(
                f"Demo accounts must use distinct emails; duplicate: {email}"
            )
        seen_emails.add(email)
        password = source_env.get(spec.password_env, "")
        resolved.append((spec, email, password))

    required_roles = {spec.role_name for spec in DEMO_ACCOUNT_SPECS}
    roles_by_name = {
        role.name: role
        for role in session.scalars(
            select(Role).where(Role.name.in_(required_roles))
        ).all()
    }
    missing_roles = sorted(required_roles - set(roles_by_name))
    if missing_roles:
        raise RuntimeError(
            "Roles are missing; run database migrations first: "
            + ", ".join(missing_roles)
        )

    results: list[dict[str, str]] = []
    for spec, email, password in resolved:
        existing = session.scalar(select(User).where(User.email == email))
        if existing is not None:
            results.append(
                {
                    "key": spec.key,
                    "email": email,
                    "role": spec.role_name,
                    "status": "exists_skipped",
                }
            )
            continue

        if len(password) < MIN_PASSWORD_LENGTH:
            raise ValueError(
                f"Set {spec.password_env} with at least {MIN_PASSWORD_LENGTH} characters "
                f"to create missing demo account '{spec.key}'"
            )

        session.add(
            User(
                email=email,
                password_hash=hash_password(password),
                roles=[roles_by_name[spec.role_name]],
            )
        )
        results.append(
            {
                "key": spec.key,
                "email": email,
                "role": spec.role_name,
                "status": "created",
            }
        )

    return results


def main() -> None:
    try:
        with SessionLocal.begin() as session:
            outcomes = provision_demo_accounts(session)
    except (RuntimeError, ValueError) as exc:
        raise SystemExit(str(exc)) from exc

    for item in outcomes:
        print(
            f"[{item['status']}] {item['key']}: {item['email']} (role={item['role']})"
        )


if __name__ == "__main__":
    main()
