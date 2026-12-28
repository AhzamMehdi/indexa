import asyncio
import json
import sys

import httpx
import pytest
from mcp.server.mcpserver.exceptions import ToolError

from indexa.mcp_server import create_server, summarise_audit
from conftest import BASE, ORG_JSONLD, FakeSite, page


@pytest.fixture
def fake() -> FakeSite:
    site = FakeSite()
    site.add("/robots.txt", "User-agent: GPTBot\nDisallow: /\n", content_type="text/plain")
    site.add("/", page(head=ORG_JSONLD, links=("/a", "/missing")))
    site.add("/a", page("Second page title for tests", description=None))
    return site


def call(server, name, **arguments):
    """Returns (is_error, text). In-process the SDK raises ToolError; over MCP it
    becomes an error result, as test_stdio_round_trip shows."""
    try:
        result = asyncio.run(server.call_tool(name, arguments))
    except ToolError as exc:
        return True, str(exc)
    return result.is_error, "".join(block.text for block in result.content)


def test_tools_are_listed_read_only():
    tools = asyncio.run(create_server().list_tools())
    names = {tool.name for tool in tools}
    assert names == {
        "audit_website", "check_page", "check_robots_txt", "test_robots_txt", "check_sitemaps",
        "check_llms_txt", "check_structured_data", "core_web_vitals", "explain_rule",
        "list_visibility_runs", "visibility_report", "compare_visibility_runs", "list_skill_results", "skill_result",
        "list_experiments", "experiment_report",
    }
    assert all(tool.annotations.read_only_hint for tool in tools)


def test_audit_summary_groups_findings_with_evidence(fake):
    error, text = call(create_server(transport=fake.transport()), "audit_website", url="example.test", max_pages=5)
    assert not error
    assert text.startswith("Website audit of https://example.test/")
    assert "Crawlers blocked from the start URL by robots.txt: GPTBot" in text
    assert "[ERROR] Internal link is broken (links.broken_internal): 1 found" in text
    assert "https://example.test/missing" in text and "Fix: " in text
    # errors are listed before warnings and notices
    assert text.index("[ERROR]") < text.index("[WARNING]") < text.index("[NOTICE]")


def test_summary_caps_examples_per_rule():
    findings = [
        {"rule_id": "canonical.missing", "severity": "notice", "title": "No canonical", "message": f"m{i}",
         "url": f"{BASE}/p{i}", "evidence": {}, "recommendation": "Add one."}
        for i in range(8)
    ]
    report = {
        "site": {"start_url": f"{BASE}/"},
        "summary": {"pages_crawled": 8, "indexable_pages": 8, "truncated": True,
                    "findings": {"error": 0, "warning": 0, "notice": 8}},
        "robots": {}, "findings": findings,
    }
    text = summarise_audit(report, examples=3)
    assert text.count("  - https://") == 3 and "...and 5 more" in text
    assert "raise max_pages" in text


def test_unsafe_targets_are_refused(fake):
    server = create_server(transport=fake.transport())
    for tool in ("audit_website", "check_page", "check_robots_txt", "check_sitemaps", "check_llms_txt"):
        error, text = call(server, tool, url="http://169.254.169.254/")
        assert error, tool
    error, text = call(server, "check_robots_txt", url="http://localhost:3000/")
    assert error and "--allow-private" in text


def test_robots_tester_and_rules(fake):
    server = create_server(transport=httpx.MockTransport(lambda r: pytest.fail("network used")))
    error, text = call(server, "test_robots_txt", robots_txt="User-agent: *\nDisallow: /cart\n", url=f"{BASE}/cart/1", agent="MyBot")
    data = json.loads(text)
    assert not error and data["crawlers"][0] == {"agent": "MyBot", "allowed": False, "matched_rule": "Disallow: /cart", "line": 2}

    error, text = call(server, "explain_rule", rule_id="links.broken_internal")
    assert not error and json.loads(text)["severity"] == "error"
    error, text = call(server, "explain_rule", rule_id="nope")
    assert error


def test_structured_data_from_paste(fake):
    error, text = call(create_server(), "check_structured_data", jsonld='{"@context":"https://schema.org","@type":"Organization","name":"X"}')
    assert not error and json.loads(text)["blocks"][0]["types"] == ["Organization"]
    error, _ = call(create_server(), "check_structured_data")
    assert error


def test_stdio_round_trip(tmp_path):
    """Starts `python -m indexa mcp` the way a linked app does and talks MCP to it,
    which also proves nothing else writes to stdout."""
    from mcp.client.session import ClientSession
    from mcp.client.stdio import StdioServerParameters, stdio_client

    async def session():
        params = StdioServerParameters(command=sys.executable, args=["-m", "indexa", "mcp"], cwd=tmp_path)
        async with stdio_client(params) as (read, write):
            async with ClientSession(read, write) as client:
                await client.initialize()
                tools = await client.list_tools()
                result = await client.call_tool("test_robots_txt", {"robots_txt": "User-agent: *\nDisallow: /\n", "url": "https://example.com/x"})
                return tools, result

    tools, result = asyncio.run(asyncio.wait_for(session(), 60))
    assert "audit_website" in {tool.name for tool in tools.tools}
    assert not result.is_error and '"allowed":false' in result.content[0].text
