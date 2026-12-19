from indexa.crawler.robots import RobotsTxt

ROBOTS = """
# comment
User-agent: *
Disallow: /private/
Allow: /private/public-page
Disallow: /*.pdf$
Disallow: /search?

User-agent: GPTBot
User-agent: CCBot
Disallow: /

User-agent: Googlebot
Disallow:

Sitemap: https://example.test/sitemap.xml
Sitemap: https://example.test/news.xml
this line is broken
"""


def test_groups_and_sitemaps():
    robots = RobotsTxt.parse(ROBOTS)
    assert [g.agents for g in robots.groups] == [["*"], ["gptbot", "ccbot"], ["googlebot"]]
    assert robots.sitemaps == ["https://example.test/sitemap.xml", "https://example.test/news.xml"]
    assert robots.invalid_lines == [18]


def test_longest_match_wins():
    robots = RobotsTxt.parse(ROBOTS)
    assert not robots.is_allowed("indexabot", "/private/secret")
    assert robots.is_allowed("indexabot", "/private/public-page")


def test_wildcards_and_end_anchor():
    robots = RobotsTxt.parse(ROBOTS)
    assert not robots.is_allowed("anybot", "/files/report.pdf")
    assert robots.is_allowed("anybot", "/files/report.pdf.html")
    assert not robots.is_allowed("anybot", "/search?q=shoes")
    assert robots.is_allowed("anybot", "/search")


def test_specific_group_replaces_star_group():
    robots = RobotsTxt.parse(ROBOTS)
    assert not robots.is_allowed("GPTBot", "/")
    assert not robots.is_allowed("ccbot", "/about")
    # Googlebot has its own group with an empty Disallow, so /private/ is allowed for it.
    assert robots.is_allowed("Googlebot", "/private/secret")


def test_allow_wins_a_tie():
    robots = RobotsTxt.parse("User-agent: *\nDisallow: /page\nAllow: /page\n")
    assert robots.is_allowed("bot", "/page")


def test_decision_reports_matching_rule():
    decision = RobotsTxt.parse(ROBOTS).decide("gptbot", "/")
    assert not decision.allowed
    assert decision.rule.directive == "Disallow: /"
    assert decision.group_agent == "gptbot"


def test_robots_txt_itself_is_always_allowed():
    assert RobotsTxt.parse("User-agent: *\nDisallow: /\n").is_allowed("bot", "/robots.txt")


def test_rules_before_any_user_agent_are_invalid():
    robots = RobotsTxt.parse("Disallow: /x\nUser-agent: *\nDisallow: /y\n")
    assert robots.invalid_lines == [1]
    assert robots.is_allowed("bot", "/x")


def test_agent_version_suffix_is_ignored():
    robots = RobotsTxt.parse("User-agent: Googlebot/2.1\nDisallow: /\n")
    assert not robots.is_allowed("googlebot", "/a")
