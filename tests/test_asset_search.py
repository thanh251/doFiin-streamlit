from types import SimpleNamespace
from urllib.parse import parse_qs, urlparse

from dashboard.asset_search import suggestions


def test_search_returns_selectable_ids_and_provider_labels():
    calls = []

    def request(method, path):
        calls.append((method, path))
        return dict(
            items=[dict(id="id-1", symbol="TSLA", name="Tesla from Alpaca")], next_offset=None
        )

    catalog = {}
    rows, page = suggestions(SimpleNamespace(request=request), "  TSLA & co  ", catalog)
    assert rows == [("TSLA · Tesla from Alpaca", "id-1")]
    assert catalog["id-1"]["symbol"] == "TSLA"
    assert parse_qs(urlparse(calls[0][1]).query)["query"] == ["TSLA & co"]
    assert suggestions(SimpleNamespace(request=request), " ", catalog) == ([], None)
    assert len(calls) == 1
