"""Brand profiles (PRD §6.2) and finding brands in AI answers (V0-025).

A profile is user-supplied reference data, not verified truth. Matching is
literal: case-insensitive, Unicode-normalised, on word boundaries, so
"Acme" matches "ACME's pricing" but not "Acmeville".
"""

from __future__ import annotations

import json
import re
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import yaml


class BrandError(ValueError):
    pass


def normalise(text: str) -> str:
    return unicodedata.normalize("NFKC", text).casefold()


def domain_of(url: str) -> str:
    """Host without "www.", lower-cased; "" if the URL has none."""
    try:
        host = urlsplit(url if "//" in url else f"//{url}").hostname or ""
    except ValueError:
        return ""
    host = host.lower().rstrip(".")
    return host[4:] if host.startswith("www.") else host


def same_site(domain: str, site_domain: str) -> bool:
    """Whether ``domain`` is ``site_domain`` or one of its subdomains."""
    return bool(domain and site_domain) and (domain == site_domain or domain.endswith("." + site_domain))


@dataclass(frozen=True)
class Entity:
    """A brand or competitor: names to look for in answers, and its website."""

    name: str
    aliases: tuple[str, ...] = ()
    website: str = ""

    @property
    def domain(self) -> str:
        return domain_of(self.website) if self.website else ""

    @property
    def names(self) -> tuple[str, ...]:
        names = [self.name, *self.aliases]
        if self.domain:
            names.append(self.domain)
        return tuple(dict.fromkeys(n for n in names if n.strip()))


@dataclass(frozen=True)
class Offering:
    name: str
    description: str = ""


@dataclass(frozen=True)
class BrandProfile:
    brand: Entity
    products: tuple[Offering, ...] = ()
    services: tuple[Offering, ...] = ()
    markets: tuple[str, ...] = ()
    official_descriptions: tuple[str, ...] = ()
    competitors: tuple[Entity, ...] = field(default_factory=tuple)

    @property
    def name(self) -> str:
        return self.brand.name

    def to_dict(self) -> dict[str, Any]:
        return {
            "brand_name": self.brand.name,
            "website": self.brand.website,
            "aliases": list(self.brand.aliases),
            "products": [{"name": o.name, "description": o.description} for o in self.products],
            "services": [{"name": o.name, "description": o.description} for o in self.services],
            "markets": list(self.markets),
            "official_descriptions": list(self.official_descriptions),
            "competitors": [{"name": c.name, "website": c.website, "aliases": list(c.aliases)} for c in self.competitors],
        }


def _strings(value: Any, field_name: str) -> tuple[str, ...]:
    if value is None:
        return ()
    if isinstance(value, str):
        value = [value]
    if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
        raise BrandError(f"{field_name} must be a list of text")
    return tuple(v.strip() for v in value if v.strip())


def _offerings(value: Any, field_name: str) -> tuple[Offering, ...]:
    out = []
    for item in value or []:
        if isinstance(item, str) and item.strip():
            out.append(Offering(item.strip()))
        elif isinstance(item, dict) and isinstance(item.get("name"), str) and item["name"].strip():
            out.append(Offering(item["name"].strip(), str(item.get("description", "")).strip()))
        else:
            raise BrandError(f"each of {field_name} needs a name")
    return tuple(out)


def parse_profile(data: Any) -> BrandProfile:
    if not isinstance(data, dict):
        raise BrandError("the brand profile must be a mapping")
    name = data.get("brand_name")
    if not isinstance(name, str) or not name.strip():
        raise BrandError("brand_name is required")
    website = data.get("website") or ""
    if not isinstance(website, str):
        raise BrandError("website must be text")
    competitors = []
    for item in data.get("competitors") or []:
        if isinstance(item, str) and item.strip():
            competitors.append(Entity(item.strip()))
        elif isinstance(item, dict) and isinstance(item.get("name"), str) and item["name"].strip():
            competitors.append(
                Entity(item["name"].strip(), _strings(item.get("aliases"), "competitor aliases"), str(item.get("website") or ""))
            )
        else:
            raise BrandError("each competitor needs a name")
    return BrandProfile(
        brand=Entity(name.strip(), _strings(data.get("aliases"), "aliases"), website.strip()),
        products=_offerings(data.get("products"), "products"),
        services=_offerings(data.get("services"), "services"),
        markets=_strings(data.get("markets"), "markets"),
        official_descriptions=_strings(data.get("official_descriptions"), "official_descriptions"),
        competitors=tuple(competitors),
    )


def load_profile(path: str | Path) -> BrandProfile:
    path = Path(path)
    try:
        text = path.read_text(encoding="utf-8")
        data = json.loads(text) if path.suffix == ".json" else yaml.safe_load(text)
    except OSError as exc:
        raise BrandError(f"can't read {path}: {exc.strerror or exc}") from None
    except (ValueError, yaml.YAMLError) as exc:
        raise BrandError(f"{path} isn't valid {'JSON' if path.suffix == '.json' else 'YAML'}: {exc}") from None
    return parse_profile(data)


class Matcher:
    """Finds an entity's names in text."""

    def __init__(self, names: tuple[str, ...]):
        patterns = []
        for name in sorted({normalise(n.strip()) for n in names if n.strip()}, key=len, reverse=True):
            body = r"\s+".join(re.escape(part) for part in name.split())
            patterns.append(body)
        self._pattern = re.compile(r"(?<!\w)(?:" + "|".join(patterns) + r")(?!\w)") if patterns else None

    def first(self, normalised_text: str) -> int | None:
        """Character offset of the first match in already-normalised text, or None."""
        if self._pattern is None:
            return None
        match = self._pattern.search(normalised_text)
        return match.start() if match else None

    def count(self, normalised_text: str) -> int:
        return len(self._pattern.findall(normalised_text)) if self._pattern else 0
