"""End-to-end CLI tests against a real HTTP server on 127.0.0.1."""

import json

import pytest

from indexa.cli import main
from conftest import page


@pytest.fixture
def served(local_server):
    server, routes = local_server
    routes["/"] = (200, "text/html; charset=utf-8", page(links=("/a",)).encode())
    routes["/a"] = (200, "text/html; charset=utf-8", page("Second page title here", links=("/",)).encode())
    return f"http://127.0.0.1:{server.server_address[1]}/"


def test_audit_writes_json_report(served, tmp_path, capsys):
    out = tmp_path / "report.json"
    code = main(["audit", served, "--allow-private", "-o", str(out), "-q"])
    assert code == 0
    report = json.loads(out.read_text(encoding="utf-8"))
    assert report["summary"]["html_pages"] == 2
    assert report["provenance"]["interface"] == "cli"


def test_private_target_is_refused_without_flag(served, capsys):
    assert main(["audit", served, "-q"]) == 2
    assert "--allow-private" in capsys.readouterr().err


def test_fail_on_threshold(served):
    # The test site has notices (no robots.txt, no sitemap...) but no errors.
    assert main(["audit", served, "--allow-private", "-q", "--format", "json", "--fail-on", "error"]) == 0
    assert main(["audit", served, "--allow-private", "-q", "--format", "json", "--fail-on", "notice"]) == 1


def test_unreachable_site_exits_3(local_server):
    server, _ = local_server
    port = server.server_address[1]
    server.shutdown()
    server.server_close()
    assert main(["audit", f"http://127.0.0.1:{port}/", "--allow-private", "-q", "--timeout", "2"]) == 3


def test_markdown_from_extension_and_report_command(served, tmp_path, capsys):
    md = tmp_path / "report.md"
    assert main(["audit", served, "--allow-private", "-q", "-o", str(md)]) == 0
    assert md.read_text(encoding="utf-8").startswith("# Website audit: 127.0.0.1")

    js = tmp_path / "report.json"
    main(["audit", served, "--allow-private", "-q", "-o", str(js)])
    capsys.readouterr()
    assert main(["report", str(js), "--format", "markdown"]) == 0
    assert "## Summary" in capsys.readouterr().out


def test_config_file(served, tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "indexa.toml").write_text("[audit]\nmax_pages = 1\nfail_on = 'notice'\n", encoding="utf-8")
    assert main(["audit", served, "--allow-private", "-q", "--format", "json"]) == 1
    report = json.loads(capsys.readouterr().out)
    assert report["provenance"]["settings"]["max_pages"] == 1
    assert report["summary"]["pages_crawled"] == 1


def test_bad_config_is_a_usage_error(tmp_path, capsys):
    bad = tmp_path / "bad.toml"
    bad.write_text("[audit]\nmax_pagez = 3\n", encoding="utf-8")
    assert main(["config", "--config", str(bad)]) == 2
    assert "unknown key audit.max_pagez" in capsys.readouterr().err


def test_config_never_prints_secrets(monkeypatch, capsys):
    monkeypatch.setenv("PAGESPEED_API_KEY", "SECRET123")
    assert main(["config"]) == 0
    out = capsys.readouterr().out
    assert "SECRET123" not in out
    assert "from the PAGESPEED_API_KEY environment variable" in out


def test_rules_command(capsys):
    assert main(["rules", "--format", "json"]) == 0
    rules = json.loads(capsys.readouterr().out)
    ids = [r["id"] for r in rules]
    assert len(ids) == len(set(ids)) and "links.broken_internal" in ids


def test_invalid_url(capsys):
    assert main(["audit", "ftp://example.com"]) == 2


def test_rules_reference_is_up_to_date(capsys):
    """docs/rules.md must match the registry: regenerate it with `indexa rules --format markdown`."""
    from pathlib import Path

    assert main(["rules", "--format", "markdown"]) == 0
    generated = capsys.readouterr().out
    committed = (Path(__file__).parent.parent / "docs" / "rules.md").read_text(encoding="utf-8")
    assert generated == committed
