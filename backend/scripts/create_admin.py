"""Create the FIRST system administrator account.

    docker compose run --rm api python -m scripts.create_admin --employee-no 12345 --name-ar "..."

The password is asked for interactively (not echoed, never on the command line, so it does
not end up in shell history). For automation it can be piped in with --password-stdin.

Refuses to run if a system administrator already exists: further accounts are created in
the web app by that administrator, so every account creation is audited with an actor.
"""

import argparse
import getpass
import sys

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.db import get_sessionmaker
from app.core.security import hash_password, password_problems
from app.models import User
from app.models.identity import Role, UserStatus
from app.schemas.users import UserCreate
from app.services import audit


class BootstrapError(Exception):
    pass


def create_first_admin(db: Session, *, employee_no: str, name_ar: str, password: str) -> User:
    if db.scalars(select(User.id).where(User.role == Role.SYS_ADMIN)).first():
        raise BootstrapError("A system administrator already exists. Use the web app instead.")
    # Reuse the API's validation rules for the employee number.
    employee_no = UserCreate.model_validate(
        {
            "employee_no": employee_no,
            "full_name_ar": name_ar,
            "role": "sys_admin",
            "initial_password": password,
        }
    ).employee_no
    if db.scalars(select(User.id).where(User.employee_no == employee_no)).first():
        raise BootstrapError(f"Employee number {employee_no} is already in use.")
    problems = password_problems(password, employee_no=employee_no)
    if problems:
        raise BootstrapError("Password rejected: " + ", ".join(problems))

    user = User(
        employee_no=employee_no,
        full_name_ar=name_ar.strip(),
        role=Role.SYS_ADMIN,
        status=UserStatus.ACTIVE,
        password_hash=hash_password(password),
        # The operator chose this password themselves, so no forced change.
        must_change_password=False,
    )
    db.add(user)
    db.flush()
    audit.record(
        db,
        action="user.bootstrap_admin",
        entity="user",
        entity_id=user.id,
        after=audit.user_snapshot(user),
        reason="created with scripts.create_admin",
    )
    return user


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--employee-no", required=True)
    parser.add_argument("--name-ar", required=True, help="Full name in Arabic")
    parser.add_argument("--password-stdin", action="store_true")
    args = parser.parse_args(argv)

    if args.password_stdin:
        password = sys.stdin.readline().rstrip("\n")
    else:
        password = getpass.getpass("Password: ")
        if getpass.getpass("Repeat password: ") != password:
            print("Passwords do not match.", file=sys.stderr)
            return 1

    try:
        with get_sessionmaker()() as db, db.begin():
            user = create_first_admin(
                db, employee_no=args.employee_no, name_ar=args.name_ar, password=password
            )
            print(f"System administrator {user.employee_no} created.")
    except (BootstrapError, ValueError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
