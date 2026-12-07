"""Configuration loader and URL/domain helpers for B2B Lead Finder Workflow."""

import json
import os
from pathlib import Path
from urllib.parse import urlparse

import requests

BASE_DIR = Path(__file__).resolve().parent
OUTPUT_DIR = BASE_DIR / "output"
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)


def load_env_file() -> None:
    """Load key=value pairs from local .env into os.environ if not already set."""
    env_path = BASE_DIR / ".env"
    if not env_path.exists():
        return
    for line in env_path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        os.environ.setdefault(k.strip(), v.strip())


def get_serper_key() -> str:
    """Return Serper API key from .env or environment."""
    load_env_file()
    key = os.environ.get("SERPER_API_KEY", "").strip()
    if not key or "your_serper_api_key" in key:
        raise RuntimeError("SERPER_API_KEY is missing or not configured in .env.")
    return key


def get_bettercontact_key() -> str:
    """Return BetterContact API key from .env, environment, or ~/.bettercontactrc."""
    load_env_file()
    key = os.environ.get("BETTERCONTACT_API_KEY", "").strip()
    if key and "your_bettercontact_api_key" not in key:
        return key
    rc_path = Path.home() / ".bettercontactrc"
    if rc_path.exists():
        data = json.loads(rc_path.read_text(encoding="utf-8"))
        key = data.get("api_key", "").strip()
    if not key:
        raise RuntimeError("BETTERCONTACT_API_KEY is missing in .env or ~/.bettercontactrc.")
    return key


def resolve_website_url(url: str, timeout: int = 8) -> str:
    """Resolve Google /goto?url=... redirects to the actual company website URL."""
    if not url:
        return ""
    if "google.com/goto" not in url:
        return url
    for method in (requests.head, requests.get):
        try:
            resp = method(
                url,
                allow_redirects=True,
                timeout=timeout,
                headers={"User-Agent": "Mozilla/5.0"},
                **({"stream": True} if method is requests.get else {}),
            )
            if method is requests.get:
                resp.close()
            if resp.url and "google.com/goto" not in resp.url:
                return resp.url
        except requests.RequestException:
            continue
    return url


def extract_domain(url: str) -> str:
    """Extract clean root domain (without www.) from a URL."""
    if not url:
        return ""
    if not url.startswith(("http://", "https://")):
        url = "https://" + url
    parsed = urlparse(url)
    host = parsed.netloc.lower().split(":")[0]
    if host.startswith("www."):
        host = host[4:]
    return host
