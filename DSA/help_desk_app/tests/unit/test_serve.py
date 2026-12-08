from app.serve import ensure_jwt_secret


def test_generates_a_long_random_secret_when_missing_or_empty():
    first, second = {}, {"JWT_SECRET": ""}
    ensure_jwt_secret(first)
    ensure_jwt_secret(second)
    assert len(first["JWT_SECRET"]) >= 48
    assert first["JWT_SECRET"] != second["JWT_SECRET"]


def test_keeps_a_provided_secret():
    env = {"JWT_SECRET": "mine"}
    ensure_jwt_secret(env)
    assert env["JWT_SECRET"] == "mine"
