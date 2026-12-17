"""Securely reset passwords for the three seeded demo accounts.

Passwords are read from DEMO_ADMIN_PASSWORD / DEMO_MANAGER_PASSWORD /
DEMO_RESIDENT_PASSWORD environment variables or hidden interactive prompts.
Plaintext passwords are never printed, logged, or written to disk.

Run from the backend directory:

    python -m app.reset_demo_passwords
"""

from sqlalchemy import select

from app.core.security import hash_password
from app.database.session import SessionLocal, get_engine
from app.models.user import User
from app.seed_demo import read_password

DEMO_ACCOUNTS = {
    "anish@gmail.com": "Admin",
    "nandy@gmail.com": "Manager",
    "ravi@gmail.com": "Resident",
}


def main() -> int:
    engine = get_engine()
    if engine.dialect.name != "postgresql":
        print("Demo password reset requires PostgreSQL.")
        return 1

    try:
        passwords = {
            email: read_password(label) for email, label in DEMO_ACCOUNTS.items()
        }
    except (EOFError, KeyboardInterrupt, RuntimeError) as error:
        print(f"Demo password reset cancelled: {error}")
        return 1

    with SessionLocal(bind=engine) as db:
        for email, password in passwords.items():
            user = db.scalar(select(User).where(User.email == email))
            if user is None:
                print(f"Demo account {email} not found; no changes made.")
                return 1
            user.hashed_password = hash_password(password)
            user.is_active = True
        db.commit()

    for email in DEMO_ACCOUNTS:
        print(f"Password reset for {email}")
    print("Done. Passwords were not displayed or stored.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
