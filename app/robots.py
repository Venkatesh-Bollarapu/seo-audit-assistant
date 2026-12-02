"""A small robots.txt parser that follows RFC 9309.

Why not urllib.robotparser? Its behaviour depends on the Python version:
older releases apply the FIRST rule in the file that matches a path and ignore
the '*' / '$' wildcards, while the RFC (and Google) use the LONGEST matching rule.
The Python 3.13.18 I tested on does follow the RFC, but a reviewer on an older
Python would get different results for the same site. With "Disallow: /" followed
by "Allow: /blog", first-match blocks /blog; longest-match allows it.
One of our metrics is "which bots may read this site", so the answer must not
depend on the installed Python. This parser is ~60 lines and fully tested.
"""
import re
from dataclasses import dataclass, field


@dataclass
class Group:
    agents: list[str] = field(default_factory=list)
    rules: list[tuple[bool, str]] = field(default_factory=list)   # (allow?, path pattern)


class RobotsTxt:
    def __init__(self, text: str = "", allow_all: bool = False):
        self.allow_all = allow_all
        self.groups: list[Group] = []
        self.sitemaps: list[str] = []
        if text:
            self._parse(text)

    def _parse(self, text: str) -> None:
        current: Group | None = None
        last_was_agent = False
        for raw_line in text.splitlines():
            line = raw_line.split("#", 1)[0].strip()
            if ":" not in line:
                continue
            key, value = (p.strip() for p in line.split(":", 1))
            key = key.lower()
            if key == "user-agent":
                # Consecutive user-agent lines share one group.
                if current is None or not last_was_agent:
                    current = Group()
                    self.groups.append(current)
                current.agents.append(value.lower())
                last_was_agent = True
            elif key in ("allow", "disallow"):
                last_was_agent = False
                if current is None:
                    continue           # rule before any user-agent line: ignored per RFC
                if key == "disallow" and value == "":
                    continue           # "Disallow:" with no path means allow everything
                current.rules.append((key == "allow", value))
            elif key == "sitemap":
                self.sitemaps.append(value)
            else:
                last_was_agent = False

    def _rules_for(self, agent: str) -> list[tuple[bool, str]]:
        """Pick the group(s) whose user-agent matches our product token.
        A specific match beats '*'. Multiple matching groups are merged (RFC 9309)."""
        agent = agent.lower()
        specific = [g for g in self.groups if any(a != "*" and a == agent for a in g.agents)]
        if specific:
            return [r for g in specific for r in g.rules]
        star = [g for g in self.groups if "*" in g.agents]
        return [r for g in star for r in g.rules]

    @staticmethod
    def _matches(pattern: str, path: str) -> bool:
        regex = re.escape(pattern).replace(r"\*", ".*")
        if regex.endswith(r"\$"):
            regex = regex[:-2] + "$"
        return re.match(regex, path) is not None

    def can_fetch(self, agent: str, path: str) -> bool:
        if self.allow_all:
            return True
        path = path or "/"
        best_len, allowed = -1, True
        for is_allow, pattern in self._rules_for(agent):
            if self._matches(pattern, path):
                # Longest pattern wins; on a tie, Allow wins (RFC 9309 / Google).
                if len(pattern) > best_len or (len(pattern) == best_len and is_allow):
                    best_len, allowed = len(pattern), is_allow
        return allowed
