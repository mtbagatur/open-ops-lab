import asyncio
import json

import pytest

from server import instant_query, range_query, validate_query


@pytest.mark.parametrize("query", ["", "x" * 501, "up; delete", "up\nfoo", "{}", '{__name__=~".*"}'])
def test_rejects_invalid_queries(query):
    with pytest.raises(ValueError):
        validate_query(query)


def test_rejects_out_of_bounds_range():
    with pytest.raises(ValueError):
        range_query("up", minutes=361)


def test_mocked_prometheus_success(monkeypatch):
    def fake_get(path, params=None):
        assert path == "query"
        assert params == {"query": "up"}
        return {"data": {"result": [{"metric": {"__name__": "up"}, "value": [1, "1"]}]}}

    monkeypatch.setattr("server._prometheus_get", fake_get)
    assert json.loads(instant_query("up"))[0]["metric"]["__name__"] == "up"


def test_only_read_query_routes_are_used(monkeypatch):
    paths = []
    monkeypatch.setattr("server._prometheus_get", lambda path, params=None: paths.append(path) or {"data": {"result": []}})
    instant_query("up")
    range_query("up")
    assert paths == ["query", "query_range"]


def test_rejects_unknown_api_route():
    import server

    with pytest.raises(ValueError):
        server._prometheus_get("admin/tsdb/delete_series", {})


def test_server_starts_and_registers_both_tools(monkeypatch):
    from mcp.server.fastmcp import FastMCP

    import server

    started = []
    monkeypatch.setattr(FastMCP, "run", lambda self, *args, **kwargs: started.append(self))
    server.main()
    assert [tool.name for tool in asyncio.run(started[0].list_tools())] == ["instant_query", "range_query"]
