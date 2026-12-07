"""Set a user's password from the command line: python -m app.utils.reset_password <username>

The password is typed at a hidden prompt, so it never appears on screen, in shell history or in logs.
"""
import sys
from getpass import getpass

from werkzeug.security import generate_password_hash

from app import create_app, db
from app.models.models import User


def main():
    if len(sys.argv) != 2:
        sys.exit("Usage: python -m app.utils.reset_password <username>")
    app = create_app()
    with app.app_context():
        user = User.query.filter_by(username=sys.argv[1]).first()
        if not user:
            sys.exit(f"No user named {sys.argv[1]!r}.")
        pw = getpass("New password (min 8 characters): ")
        if len(pw) < 8 or len(pw) > 128:
            sys.exit("Password must be 8 to 128 characters.")
        if pw != getpass("Repeat it: "):
            sys.exit("Passwords did not match.")
        user.password_hash = generate_password_hash(pw, method="pbkdf2:sha256:600000")
        db.session.commit()
        print(f"Password updated for {user.username}.")


if __name__ == "__main__":
    main()
