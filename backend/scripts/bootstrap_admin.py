"""Interactive CLI to create the initial Bootstrap ADMIN user safely.

Prompts interactively for email, username, and password (via getpass)
without default passwords and without printing any password to stdout/logs.
"""

import getpass
from pathlib import Path
import sys

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.core.database import SessionLocal
from app.modules.users.bootstrap import create_bootstrap_admin


def main() -> None:
    print("=== MRKT Bootstrap Admin Setup ===")
    email = input("Admin Email: ").strip()
    username = input("Admin Username: ").strip()
    password = getpass.getpass("Admin Password (min 8 chars): ")
    confirm = getpass.getpass("Confirm Password: ")

    if password != confirm:
        print("Error: Passwords do not match.")
        sys.exit(1)

    with SessionLocal() as db:
        result = create_bootstrap_admin(
            db,
            email=email,
            username=username,
            plain_password=password,
            commit=True,
        )

    print(
        f"Bootstrap ADMIN created successfully (user_id={result.user.id}, "
        f"email={result.user.email}, "
        f"reassigned_wallets={result.reassigned_wallets}, "
        f"reassigned_rules={result.reassigned_rules}, "
        f"reassigned_opportunities={result.reassigned_opportunities})."
    )


if __name__ == "__main__":
    main()
