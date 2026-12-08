"""Container entry point: python -m app.serve

If JWT_SECRET isn't provided, a random one is generated so `docker compose up` works on a clean
machine without ever shipping a guessable default. Tokens then stop working after a restart.
"""
import logging
import os
import secrets

import uvicorn


def ensure_jwt_secret(env=os.environ) -> None:
    if not env.get("JWT_SECRET"):
        env["JWT_SECRET"] = secrets.token_urlsafe(48)
        logging.getLogger("app.serve").warning(
            "JWT_SECRET not set: using a random one for this run (tokens won't survive a restart)"
        )


if __name__ == "__main__":
    ensure_jwt_secret()
    uvicorn.run("app.main:create_app", factory=True, host="0.0.0.0", port=8000)
