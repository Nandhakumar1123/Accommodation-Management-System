import os
import sys
from collections.abc import Callable
from getpass import getpass

from app.database.session import SessionLocal, get_engine
from app.services.admin_bootstrap import (
    AdminAlreadyProvisionedError,
    AdminBootstrapEmailInUseError,
    provision_first_admin,
)

IS_WINDOWS = os.name == "nt"


class PasswordConfirmationError(ValueError):
    """Raised when the two hidden password entries differ."""


class HiddenPasswordInputUnavailableError(RuntimeError):
    """Raised when Windows password input would fall back to echoed input."""


def read_hidden_password(prompt: str) -> str:
    if IS_WINDOWS and sys.stdin is not sys.__stdin__:
        raise HiddenPasswordInputUnavailableError(
            "Run this command directly in an interactive PowerShell terminal."
        )
    return getpass(prompt)


def read_confirmed_password(
    password_reader: Callable[[str], str] | None = None,
) -> str:
    reader = password_reader or read_hidden_password
    password = reader("New Admin password (12-128 characters): ")
    confirmation = reader("Confirm Admin password: ")
    if password != confirmation:
        raise PasswordConfirmationError
    return password


def main() -> int:
    try:
        engine = get_engine()
        if engine.dialect.name != "postgresql":
            print("Admin bootstrap refused: configure a PostgreSQL DATABASE_URL.")
            return 1

        full_name = input("Admin full name: ").strip()
        email = input("Admin email: ").strip()
        for attempt in range(3):
            try:
                password = read_confirmed_password()
                break
            except PasswordConfirmationError:
                if attempt == 2:
                    print("Admin bootstrap refused: password entries did not match.")
                    return 1
                print("Passwords did not match. Please enter both again.")

        if not 12 <= len(password) <= 128:
            print("Admin bootstrap refused: password must be 12-128 characters.")
            return 1

        with SessionLocal(bind=engine) as database:
            user = provision_first_admin(
                database,
                full_name=full_name,
                email=email,
                password=password,
            )
        print(f"Created the first Admin account for {user.email}.")
        print("Sign in through the existing login page using that email and password.")
        return 0
    except AdminAlreadyProvisionedError:
        print("Admin bootstrap refused: an Admin account already exists.")
        return 1
    except AdminBootstrapEmailInUseError:
        print("Admin bootstrap refused: that email already belongs to an account.")
        return 1
    except HiddenPasswordInputUnavailableError as error:
        print(f"Admin bootstrap refused: {error}")
        return 1
    except (EOFError, KeyboardInterrupt):
        print("\nAdmin bootstrap cancelled.")
        return 1
    except Exception as error:
        print(
            "Admin bootstrap failed ({}). Check PostgreSQL connectivity and "
            "the server-side configuration.".format(type(error).__name__)
        )
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
