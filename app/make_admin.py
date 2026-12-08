"""Make an account you registered in the app an admin:  python -m app.make_admin yourname"""

import sys

from . import db, storage


def main() -> None:
    if len(sys.argv) != 2:
        sys.exit("Usage: python -m app.make_admin <username>")
    storage.init()
    with storage.open_store() as store:
        user = store.one(db.User, username=sys.argv[1].lower())
        if not user:
            sys.exit("No such account. Register it in the app first.")
        user.role = "admin"
        store.save(user)
    print(f"{sys.argv[1]} is now an admin. Sign out and in again to see the admin portal.")


if __name__ == "__main__":
    main()
