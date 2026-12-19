"""Entrypoint: python3 server.py (optional PORT env var, default 8080)."""

from alcovia.http import run_server

if __name__ == "__main__":
    run_server()
