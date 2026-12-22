"""
auth.py

This file contains all the cryptography and authentication logic.
You wanted to learn how this works, so here is the breakdown:

1. PASSWORDS: We use `bcrypt`. Bcrypt is a hashing algorithm. 
   Hashing is a one-way mathematical function. It takes a password (e.g. "password123") 
   and turns it into a random string (e.g. "$2b$12$DkI..."). You cannot reverse a hash 
   back into the password. 
   When a user logs in, we hash the password they typed in, and check if it exactly 
   matches the hash stored in our database.

2. JWT (JSON Web Token): Once a user proves they know the password, we don't want 
   them to have to send their password on every single request. Instead, we give 
   them a temporary VIP badge: a JWT.
   A JWT contains information (like their username) and is digitally signed by the 
   server using a SECRET_KEY. If a user modifies the JWT on the client side, the 
   signature breaks, and our server will reject it.
"""

import bcrypt
import hashlib
import secrets
from datetime import datetime, timedelta, timezone
import jwt

import settings

# 1. Password Hashing Setup
# We use the bcrypt library directly

# bcrypt only uses the first 72 bytes of a password, and newer versions raise an error
# for anything longer. New accounts may not be longer than this.
MAX_PASSWORD_BYTES = 72


# Checked when a login names an unknown user, so it takes as long as for a real one and
# the response time does not reveal which usernames exist. It is the hash of a random
# value that was thrown away, at the same cost as new hashes (bcrypt's default, 12).
DUMMY_PASSWORD_HASH = "$2b$12$.GQOr5ZLrnd.kzaxC4W1LuopWaSCFqlpK635cb6.HM6k/nyF5eT4G"


def verify_password(plain_password, hashed_password):
    """Checks if the plain password matches the hashed version."""
    # Cutting at 72 bytes is deliberate: older bcrypt did the same silently, so accounts
    # made then with a longer password can still log in.
    password = plain_password.encode('utf-8')[:MAX_PASSWORD_BYTES]
    return bcrypt.checkpw(password, hashed_password.encode('utf-8'))

def get_password_hash(password):
    """Converts a plain password into a secure bcrypt hash."""
    return bcrypt.hashpw(password.encode('utf-8'), bcrypt.gensalt()).decode('utf-8')


# 2. JWT Configuration
# The key lives in settings.py: it comes from UNIFIEDSYSMON_SECRET_KEY when deploying,
# and is otherwise generated once and stored in the per-user data directory. It is
# never hardcoded here, because anyone holding it can forge tokens.
SECRET_KEY = settings.SECRET_KEY
ALGORITHM = settings.ALGORITHM
ACCESS_TOKEN_EXPIRE_MINUTES = settings.ACCESS_TOKEN_EXPIRE_MINUTES

def create_access_token(data: dict):
    """
    Creates a JWT token.
    `data` usually contains {"sub": "username"}
    """
    to_encode = data.copy()
    
    # Calculate when this token should expire
    expire = datetime.now(timezone.utc) + timedelta(minutes=ACCESS_TOKEN_EXPIRE_MINUTES)
    # jti is random, so two logins in the same second still get different tokens and
    # logging one out leaves the other alone.
    to_encode.update({"exp": expire, "jti": secrets.token_hex(16)})
    
    # Actually sign the token with our secret key
    encoded_jwt = jwt.encode(to_encode, SECRET_KEY, algorithm=ALGORITHM)
    return encoded_jwt


def token_fingerprint(token: str) -> str:
    """
    What a logged-out token is remembered by. Only the signed part (before the last dot)
    is used: the signature text can be written in more than one way and still verify.
    """
    signed_part = token.rsplit(".", 1)[0]
    return hashlib.sha256(signed_part.encode("utf-8")).hexdigest()
