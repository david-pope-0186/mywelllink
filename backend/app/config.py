"""Everything the API reads from config/ and .env, gathered in one object.

Tests build an `AppConfig` pointing at a temporary folder; the running app uses
`AppConfig.load()`, which reads the real project folder.
"""

from __future__ import annotations

import json
import logging
import os
import tomllib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
log = logging.getLogger(__name__)


@dataclass
class AppConfig:
    root: Path = ROOT
    settings: dict[str, Any] = field(default_factory=dict)
    brand: dict[str, Any] = field(default_factory=dict)
    features: dict[str, bool] = field(default_factory=dict)
    ranking: dict[str, Any] = field(default_factory=dict)
    ip_hash_salt: str = ""
    secure_cookies: bool = False          # True once served over HTTPS
    content_reload_seconds: float = 30.0  # how often to look for a newer content.xlsx
    # tests swap in fakes for the research assistant's Claude client and page fetches
    research_client_factory: Any = None
    research_page_fetcher: Any = None

    @classmethod
    def load(cls, root: Path = ROOT, **overrides: Any) -> "AppConfig":
        from dotenv import load_dotenv

        load_dotenv(root / ".env")
        cfg_dir = root / "config"

        def js(name: str) -> dict:
            p = cfg_dir / name
            return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}

        salt = os.environ.get("IP_HASH_SALT", "")
        if not salt or salt == "change-me":
            log.warning("IP_HASH_SALT is not set in .env; using a fixed development salt")
            salt = "dev-salt-not-for-production"
        cfg = cls(
            root=root,
            settings=tomllib.loads((cfg_dir / "settings.toml").read_text(encoding="utf-8")),
            brand=js("brand.json"),
            features=js("features.json"),
            ranking=js("ranking.json"),
            ip_hash_salt=salt,
            secure_cookies=os.environ.get("SECURE_COOKIES", "").lower() in ("1", "true", "yes"),
        )
        for k, v in overrides.items():
            setattr(cfg, k, v)
        return cfg

    # ---- paths -------------------------------------------------------------------
    def path(self, key: str) -> Path:
        return self.root / self.settings["storage"][key]

    @property
    def auth_db_path(self) -> Path:
        return self.root / self.settings.get("auth", {}).get("db", "data/auth.sqlite")

    @property
    def auth(self) -> dict[str, Any]:
        return self.settings.get("auth", {})
