import argparse
import getpass
import sys

from pydantic import EmailStr, TypeAdapter, ValidationError
from sqlalchemy import select

from app.core import crypto
from app.core.security import hash_password
from app.db.session import SessionLocal
from app.models.user import Role, User
from app.services import mfa as mfa_service

# Length limits (kept in sync with schemas.user.Password).
MIN_LENGTH = 12
MAX_LENGTH = 128


def create_admin(email: str) -> int:
    try:
        email = str(TypeAdapter(EmailStr).validate_python(email)).lower()
    except ValidationError:
        print("Invalid email address.", file=sys.stderr)
        return 2

    password = getpass.getpass("Password: ")
    if getpass.getpass("Confirm password: ") != password:
        print("Passwords do not match.", file=sys.stderr)
        return 2
    if not MIN_LENGTH <= len(password) <= MAX_LENGTH:
        print(f"Password must be {MIN_LENGTH}-{MAX_LENGTH} characters.", file=sys.stderr)
        return 2

    with SessionLocal() as db:
        if db.scalar(select(User).where(User.email == email)):
            print("A user with this email already exists.", file=sys.stderr)
            return 1
        db.add(User(email=email, hashed_password=hash_password(password), role=Role.ADMIN))
        db.commit()
    print(f"Admin created: {email}")
    return 0


def reset_mfa(email: str) -> int:
    """Last-resort recovery when no administrator can sign in (lost device + codes)."""
    email = email.strip().lower()
    with SessionLocal() as db:
        user = db.scalar(select(User).where(User.email == email).with_for_update())
        if user is None:
            print("User not found.", file=sys.stderr)
            return 1
        mfa_service.clear_mfa(db, user)
        db.commit()
    print(f"MFA reset and sessions revoked: {email}")
    return 0


def rotate_mfa_keys() -> int:
    """Re-encrypt every stored TOTP secret with the primary MFA_ENCRYPTION_KEY.

    Run after moving the old key to MFA_ENCRYPTION_KEYS_PREVIOUS. Exit code 1 means some
    secrets could not be decrypted: keep the previous keys until that is resolved.
    """
    rotated = failed = 0
    with SessionLocal() as db:
        users = db.scalars(select(User).where(User.mfa_secret_enc.is_not(None)).with_for_update()).all()
        for user in users:
            try:
                user.mfa_secret_enc = crypto.rotate(user.mfa_secret_enc)
                rotated += 1
            except crypto.DecryptionError:
                failed += 1
                print(f"Cannot decrypt the MFA secret of user {user.id}.", file=sys.stderr)
        db.commit()
    print(f"Re-encrypted {rotated} MFA secret(s); {failed} failed.")
    return 1 if failed else 0


def main() -> int:
    parser = argparse.ArgumentParser(prog="app.cli")
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("create-admin", help="Create an administrator (password via prompt)")
    p.add_argument("email")
    r = sub.add_parser("reset-mfa", help="Disable MFA for a user and revoke their sessions")
    r.add_argument("email")
    sub.add_parser("rotate-mfa-keys", help="Re-encrypt MFA secrets with the primary MFA_ENCRYPTION_KEY")
    args = parser.parse_args()
    if args.command == "reset-mfa":
        return reset_mfa(args.email)
    if args.command == "rotate-mfa-keys":
        return rotate_mfa_keys()
    return create_admin(args.email)


if __name__ == "__main__":
    raise SystemExit(main())
