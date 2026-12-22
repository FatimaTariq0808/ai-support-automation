"""Create or change a console user. The password is typed at a hidden prompt, never
passed as an argument (arguments end up in shell history and process lists).

    python -m scripts.create_user fatima --name "Fatima" --role admin
    python -m scripts.create_user sam --name "Sam" --role agent
    python -m scripts.create_user sam --reset-password
    python -m scripts.create_user sam --deactivate
"""

import argparse
import getpass
import re
import sys

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.auth import hash_password
from app.db.session import SessionLocal
from app.models.enums import UserRole
from app.models.user import User

MIN_PASSWORD_LENGTH = 12
USERNAME = re.compile(r"^[a-z0-9_.-]{3,64}$")


def create_user(session: Session, username: str, name: str, role: UserRole, password: str) -> User:
    username = username.strip().lower()
    if not USERNAME.match(username):
        raise ValueError("Username: 3-64 characters, letters, digits, '.', '_' or '-'")
    check_password(password)
    if session.scalar(select(User).where(User.username == username)):
        raise ValueError(f"User '{username}' already exists")
    user = User(
        username=username, display_name=name, role=role, password_hash=hash_password(password)
    )
    session.add(user)
    session.commit()
    return user


def check_password(password: str) -> None:
    if len(password) < MIN_PASSWORD_LENGTH:
        raise ValueError(f"Password must have at least {MIN_PASSWORD_LENGTH} characters")


def ask_password() -> str:
    password = getpass.getpass(f"Password (min {MIN_PASSWORD_LENGTH} characters): ")
    check_password(password)
    if password != getpass.getpass("Repeat password: "):
        raise ValueError("Passwords don't match")
    return password


def main() -> None:
    parser = argparse.ArgumentParser(description="Create or change a console user")
    parser.add_argument("username")
    parser.add_argument("--name", help="Display name (defaults to the username)")
    parser.add_argument("--role", type=UserRole, choices=list(UserRole), default=UserRole.AGENT)
    action = parser.add_mutually_exclusive_group()
    action.add_argument("--reset-password", action="store_true")
    action.add_argument("--deactivate", action="store_true")
    args = parser.parse_args()

    try:
        with SessionLocal() as session:
            if args.reset_password or args.deactivate:
                user = session.scalar(
                    select(User).where(User.username == args.username.strip().lower())
                )
                if user is None:
                    raise ValueError(f"No user '{args.username}'")
                if args.deactivate:
                    user.is_active = False
                else:
                    user.password_hash = hash_password(ask_password())
                session.commit()
                print(f"Updated {user.username}")
            else:
                user = create_user(
                    session, args.username, args.name or args.username, args.role, ask_password()
                )
                print(f"Created {user.role} '{user.username}'")
    except ValueError as exc:
        sys.exit(f"Error: {exc}")


if __name__ == "__main__":
    main()
