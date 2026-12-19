"""robots.txt parsing and matching per RFC 9309.

``urllib.robotparser`` is not used because it ignores the ``*`` and ``$``
wildcards and uses first-match rather than longest-match semantics.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

# Google documents a 500 KiB limit; content after it is ignored.
MAX_ROBOTS_BYTES = 500 * 1024


@dataclass
class RobotsRule:
    allow: bool
    pattern: str
    line: int

    def __post_init__(self) -> None:
        regex = re.escape(self.pattern).replace(r"\*", ".*")
        if regex.endswith(r"\$"):
            regex = regex[:-2] + "$"
        self._regex = re.compile(regex, re.DOTALL)

    def matches(self, path: str) -> bool:
        return self._regex.match(path) is not None

    @property
    def directive(self) -> str:
        return f"{'Allow' if self.allow else 'Disallow'}: {self.pattern}"


@dataclass
class RobotsGroup:
    agents: list[str] = field(default_factory=list)
    rules: list[RobotsRule] = field(default_factory=list)
    crawl_delay: float | None = None


@dataclass
class RobotsDecision:
    allowed: bool
    rule: RobotsRule | None
    group_agent: str | None


@dataclass
class RobotsTxt:
    groups: list[RobotsGroup] = field(default_factory=list)
    sitemaps: list[str] = field(default_factory=list)
    invalid_lines: list[int] = field(default_factory=list)

    @classmethod
    def parse(cls, text: str) -> "RobotsTxt":
        robots = cls()
        current: RobotsGroup | None = None
        collecting_agents = False
        for number, raw in enumerate(text.splitlines(), start=1):
            line = raw.split("#", 1)[0].strip()
            if not line:
                continue
            if ":" not in line:
                robots.invalid_lines.append(number)
                continue
            key, value = (part.strip() for part in line.split(":", 1))
            key = key.lower()
            if key == "user-agent":
                if not collecting_agents:
                    current = RobotsGroup()
                    robots.groups.append(current)
                    collecting_agents = True
                token = value.split("/")[0].split()[0].lower() if value else ""
                if token:
                    current.agents.append(token)
                continue
            if key in ("allow", "disallow"):
                collecting_agents = False
                if current is None:
                    robots.invalid_lines.append(number)
                    continue
                # An empty Disallow means "allow everything" and adds no rule.
                if value:
                    current.rules.append(RobotsRule(allow=key == "allow", pattern=value, line=number))
                continue
            if key == "sitemap":
                if value:
                    robots.sitemaps.append(value)
                continue
            if key == "crawl-delay":
                collecting_agents = False
                if current is not None:
                    try:
                        current.crawl_delay = float(value)
                    except ValueError:
                        robots.invalid_lines.append(number)
                continue
            collecting_agents = False
            # Other fields (host, clean-param, ...) are extensions; ignore them.
        return robots

    def _rules_for(self, agent: str) -> tuple[list[RobotsRule], str | None]:
        agent = agent.lower()
        exact = [g for g in self.groups if agent in g.agents]
        if exact:
            return [r for g in exact for r in g.rules], agent
        star = [g for g in self.groups if "*" in g.agents]
        if star:
            return [r for g in star for r in g.rules], "*"
        return [], None

    def has_group_for(self, agent: str) -> bool:
        return any(agent.lower() in g.agents for g in self.groups)

    def decide(self, agent: str, path: str) -> RobotsDecision:
        """Longest matching rule wins; on a tie, Allow wins (RFC 9309 §2.2.2)."""
        if path == "/robots.txt":
            return RobotsDecision(True, None, None)
        rules, group_agent = self._rules_for(agent)
        best: RobotsRule | None = None
        for rule in rules:
            if not rule.matches(path):
                continue
            if best is None or len(rule.pattern) > len(best.pattern) or (
                len(rule.pattern) == len(best.pattern) and rule.allow and not best.allow
            ):
                best = rule
        return RobotsDecision(allowed=best is None or best.allow, rule=best, group_agent=group_agent)

    def is_allowed(self, agent: str, path: str) -> bool:
        return self.decide(agent, path).allowed


ALLOW_ALL = RobotsTxt()
DISALLOW_ALL = RobotsTxt(groups=[RobotsGroup(agents=["*"], rules=[RobotsRule(False, "/", 0)])])
