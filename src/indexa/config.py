"""Configuration: defaults < config file < environment < command-line flags.

The config file is TOML, read from ``--config`` or ``./indexa.toml``.
Secrets never come from the config file, so it can be committed safely: keys
are read from environment variables or the OS credential store
(``indexa connect``).
"""

from __future__ import annotations

import os
import tomllib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from indexa.crawler.crawler import DEFAULT_USER_AGENT

DEFAULT_CONFIG_FILE = "indexa.toml"
SEVERITY_THRESHOLDS = ("error", "warning", "notice", "never")
PAGESPEED_STRATEGIES = ("mobile", "desktop", "both")
PAGESPEED_KEY_ENV = "PAGESPEED_API_KEY"


class ConfigError(ValueError):
    pass


@dataclass
class AuditSettings:
    max_pages: int = 100
    max_depth: int = 10
    concurrency: int = 4
    timeout: float = 15.0
    respect_robots: bool = True
    use_sitemaps: bool = True
    user_agent: str = DEFAULT_USER_AGENT
    allowed_ports: list[int] = field(default_factory=lambda: [80, 443, 8080, 8443])
    fail_on: str = "never"


@dataclass
class PageSpeedSettings:
    enabled: bool = False
    strategy: str = "mobile"


@dataclass
class Settings:
    audit: AuditSettings = field(default_factory=AuditSettings)
    pagespeed: PageSpeedSettings = field(default_factory=PageSpeedSettings)
    source: str | None = None

    @property
    def pagespeed_api_key(self) -> str | None:
        from indexa.ai import credentials

        return credentials.get("pagespeed").key

    def pagespeed_strategies(self) -> list[str]:
        if not self.pagespeed.enabled:
            return []
        return ["mobile", "desktop"] if self.pagespeed.strategy == "both" else [self.pagespeed.strategy]

    def to_display(self) -> dict[str, Any]:
        return {
            "source": self.source or "defaults",
            "audit": vars(self.audit),
            "pagespeed": {
                **vars(self.pagespeed),
                "api_key": _pagespeed_key_display(),
            },
        }


def _pagespeed_key_display() -> str:
    from indexa.ai import credentials

    credential = credentials.get("pagespeed")
    return credential.describe() if credential.connected else "not set (run `indexa connect pagespeed`)"


_SCHEMA: dict[str, dict[str, type | tuple[type, ...]]] = {
    "audit": {
        "max_pages": int,
        "max_depth": int,
        "concurrency": int,
        "timeout": (int, float),
        "respect_robots": bool,
        "use_sitemaps": bool,
        "user_agent": str,
        "allowed_ports": list,
        "fail_on": str,
    },
    "pagespeed": {"enabled": bool, "strategy": str},
}


def load_settings(path: str | os.PathLike | None = None) -> Settings:
    settings = Settings()
    if path is None and Path(DEFAULT_CONFIG_FILE).is_file():
        path = DEFAULT_CONFIG_FILE
    if path is None:
        return settings
    try:
        raw = tomllib.loads(Path(path).read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise ConfigError(f"config file not found: {path}") from exc
    except tomllib.TOMLDecodeError as exc:
        raise ConfigError(f"{path}: invalid TOML: {exc}") from exc

    for section, values in raw.items():
        if section not in _SCHEMA:
            raise ConfigError(f"{path}: unknown section [{section}] (expected {', '.join(_SCHEMA)})")
        if not isinstance(values, dict):
            raise ConfigError(f"{path}: [{section}] must be a table")
        target = getattr(settings, section)
        for key, value in values.items():
            if key not in _SCHEMA[section]:
                raise ConfigError(f"{path}: unknown key {section}.{key}")
            expected = _SCHEMA[section][key]
            if isinstance(value, bool) and expected is not bool:
                raise ConfigError(f"{path}: {section}.{key} has the wrong type")
            if not isinstance(value, expected):
                raise ConfigError(f"{path}: {section}.{key} has the wrong type")
            setattr(target, key, value)
    settings.source = str(path)
    validate(settings)
    return settings


def validate(settings: Settings) -> None:
    audit = settings.audit
    if audit.max_pages < 1:
        raise ConfigError("max_pages must be at least 1")
    if audit.max_depth < 0:
        raise ConfigError("max_depth must be 0 or more")
    if not 1 <= audit.concurrency <= 32:
        raise ConfigError("concurrency must be between 1 and 32")
    if audit.timeout <= 0:
        raise ConfigError("timeout must be positive")
    if audit.fail_on not in SEVERITY_THRESHOLDS:
        raise ConfigError(f"fail_on must be one of {', '.join(SEVERITY_THRESHOLDS)}")
    if not all(isinstance(p, int) and 0 < p < 65536 for p in audit.allowed_ports):
        raise ConfigError("allowed_ports must be a list of port numbers")
    if settings.pagespeed.strategy not in PAGESPEED_STRATEGIES:
        raise ConfigError(f"pagespeed strategy must be one of {', '.join(PAGESPEED_STRATEGIES)}")
