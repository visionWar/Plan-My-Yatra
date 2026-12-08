"""For someone who forgot their password:  python -m app.reset_password theirname

Make sure the person asking really owns the account first. It sets a temporary password,
shows it once and signs the account out everywhere.
"""

import secrets
import sys

from . import db, services, storage


def main() -> None:
    if len(sys.argv) != 2:
        sys.exit("Usage: python -m app.reset_password <username>")
    storage.init()
    with storage.open_store() as store:
        user = store.one(db.User, username=sys.argv[1].strip().lower())
        if not user:
            sys.exit("No such account.")
        temporary = secrets.token_urlsafe(9)
        services.set_password(store, user, temporary)
        print(f"Temporary password for {user.username}: {temporary}")
    print("Give it to them privately and ask them to change it under Account settings.")
    print("If the app says too many wrong passwords, wait 15 minutes or restart the app.")


if __name__ == "__main__":
    main()
