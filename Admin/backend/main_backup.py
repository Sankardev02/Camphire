import hashlib
import hmac
import secrets
import time

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from database import get_db_connection


# Create independent Admin API
app = FastAPI(
    title="CampHire Admin API",
    description="Backend API for the CampHire Admin Module",
    version="1.0.0"
)


# Allow the Admin frontend to communicate with this API
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost",
        "http://127.0.0.1",
        "http://localhost:80",
        "http://127.0.0.1:80"
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"]
)


# Temporary in-memory sessions
sessions = {}


class LoginRequest(BaseModel):
    username: str
    password: str


def verify_password(password, stored_hash):
    try:
        algorithm, iterations, salt, expected_hash = stored_hash.split("$")

        if algorithm != "pbkdf2_sha256":
            return False

        calculated_hash = hashlib.pbkdf2_hmac(
            "sha256",
            password.encode("utf-8"),
            salt.encode("utf-8"),
            int(iterations)
        ).hex()

        return hmac.compare_digest(
            calculated_hash,
            expected_hash
        )

    except (ValueError, TypeError):
        return False


@app.get("/")
def home():
    return {
        "message": "Welcome to CampHire Admin API",
        "module": "Admin",
        "status": "running"
    }


@app.get("/admin/health")
def health_check():
    return {
        "status": "healthy",
        "module": "CampHire Admin",
        "database": "connected"
    }


@app.post("/admin/login")
def admin_login(request: LoginRequest):
    connection = get_db_connection()

    try:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT admin_id, username, password_hash
                FROM admin_users
                WHERE username = %s
                """,
                (request.username.strip(),)
            )

            admin = cursor.fetchone()

        if not admin:
            raise HTTPException(
                status_code=401,
                detail="Invalid username or password"
            )

        if not verify_password(
            request.password,
            admin["password_hash"]
        ):
            raise HTTPException(
                status_code=401,
                detail="Invalid username or password"
            )

        token = secrets.token_urlsafe(32)

        sessions[token] = {
            "admin_id": admin["admin_id"],
            "username": admin["username"],
            "created_at": time.time()
        }

        return {
            "message": "Login successful",
            "token": token,
            "username": admin["username"]
        }

    finally:
        connection.close()