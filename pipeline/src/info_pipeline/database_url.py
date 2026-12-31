import os
import re
from urllib.parse import quote, unquote

ADDRESS = re.compile(r"(?P<user>[a-z]+://[^:/@]+):(?P<password>.*)@(?P<host>[^@]+)", re.DOTALL)
READY = re.compile(r"(?:[A-Za-z0-9\-._~!$&'()*+,;=]|%[0-9A-Fa-f]{2})*")


def _split(database_url: str) -> tuple[str, str, str] | None:
    parts = ADDRESS.fullmatch(database_url.strip())
    if parts is None:
        return None
    password = parts["password"].strip()
    encoded = password if READY.fullmatch(password) else quote(password, safe="")
    return parts["user"], encoded, parts["host"]


def with_encoded_password(database_url: str) -> str:
    parts = _split(database_url)
    if parts is None:
        return database_url.strip()
    user, password, host = parts
    return f"{user}:{password}@{host}"


def _hide(value: str) -> None:
    escaped = value.replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A")
    print(f"::add-mask::{escaped}")


def main() -> None:
    raw = os.environ["DATABASE_URL"]
    encoded = with_encoded_password(raw)
    _hide(encoded)
    parts = _split(raw)
    if parts is not None:
        _hide(parts[1])
        _hide(unquote(parts[1]))
    with open(os.environ["GITHUB_ENV"], "a", encoding="utf-8") as handed_on:
        handed_on.write(f"ENCODED_DATABASE_URL={encoded}\n")


if __name__ == "__main__":
    main()
