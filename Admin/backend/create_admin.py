import hashlib
import secrets
import getpass

from database import get_db_connection


def hash_password(password):
    salt = secrets.token_hex(16)

    hashed = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        salt.encode("utf-8"),
        200000
    ).hex()

    return f"pbkdf2_sha256$200000${salt}${hashed}"


username = input("Enter admin username: ").strip()
password = getpass.getpass("Enter admin password: ")
confirm_password = getpass.getpass("Confirm admin password: ")

if not username or not password:
    print("Username and password cannot be empty.")
    raise SystemExit

if password != confirm_password:
    print("Passwords do not match.")
    raise SystemExit

password_hash = hash_password(password)

connection = get_db_connection()

try:
    with connection.cursor() as cursor:
        cursor.execute(
            """
            INSERT INTO admin_users (username, password_hash)
            VALUES (%s, %s)
            """,
            (username, password_hash)
        )

    connection.commit()
    print("Admin account created successfully!")

except Exception as error:
    connection.rollback()
    print("Could not create admin account:", error)

finally:
    connection.close()