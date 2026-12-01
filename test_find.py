"""The answers of Crunchbase that the examples cannot show: python3 test_find.py (invented data only)."""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, "node_modules/@tommos/module-sdk/python"), HERE]
import find  # noqa: E402

OK = {"jsonrpc": "2.0", "id": 1, "result": {"structuredContent": {"count": 0, "entities": []},
                                             "_meta": {"cb/data_tokens": {"consumed": 7}}}}


def refused(text):
    try:
        find.read_answer(text)
    except RuntimeError as e:
        return str(e)
    raise AssertionError("an error was read as an answer")


assert find.read_answer(json.dumps(OK)) == ({"count": 0, "entities": []}, 7)
assert find.read_answer("event: message\ndata: " + json.dumps(OK) + "\n\n")[1] == 7
two_lines = json.dumps(OK, indent=1).replace("\n", "\r\ndata: ")           # one event over many data lines
assert find.read_answer("event: message\r\ndata: " + two_lines + "\r\n\r\n")[1] == 7
text_only = {"result": {"content": [{"type": "text", "text": json.dumps({"entities": []})}]}}
assert find.read_answer(json.dumps(text_only)) == ({"entities": []}, None)
assert "DATA_TOKENS_EXHAUSTED" in refused(json.dumps({"result": {"isError": True, "content": [
    {"type": "text", "text": "DATA_TOKENS_EXHAUSTED"}]}}))
assert "bad" in refused(json.dumps({"error": {"code": -1, "message": "bad"}}))
refused("<html>maintenance</html>")
refused(json.dumps({"result": {"structuredContent": {"message": "no"}}}))

assert find.money({"value_usd": 0}) is None and find.money(None) is None       # never 0
assert find.money({"value": 9, "currency": "EUR", "value_usd": 10.4}) == {"amount": 10, "currency": "USD"}
assert find.in_words({"amount": 8600000}) == "$8.6M" and find.in_words({"amount": 1750000000}) == "$1.8B"
assert find.the_site("https://app.acme.co.uk/x") == "acme.co.uk" and find.the_site("https://linkedin.com/company/a") is None
assert find.why_not_software(["Banking", "Financial Services"], "debt_financing")
assert find.why_not_software(["Artificial Intelligence (AI)"], "debt_financing") is None
assert find.why_not_software(["Biotechnology", "Software", "Machine Learning"])
assert find.why_not_software(["Biotechnology", "Software", "SaaS"]) is None
assert find.why_not_software(["E-Commerce"], "debt_financing") and find.why_not_software(["E-Commerce"], "series_b") is None
assert find.why_not_software(["E-Commerce", "FinTech"], "debt_financing") is None
assert find.why_not_software(["Drones", "Machine Learning"]) and find.why_not_software([]) is None


def a_fake(kind, stage=None, **more):
    return find.a_round({"uuid": "x", "url": "https://www.crunchbase.com/funding_round/x", "properties": {
        "announced_on": "2026-11-30", "investment_type": kind, "funded_organization_funding_stage": stage,
        "funded_organization_identifier": {"value": "Quaylight (fictional)"}, "money_raised": {"value_usd": 45000000},
        "funded_organization_funding_total": {"value_usd": 45000000}, **more,
        "funded_organization_website": {"value": "https://quaylight.example"},
        "funded_organization_categories": [{"value": "FinTech"}]}})


# only a real series is a round's name; the money and the stage stand apart
f = a_fake("series_c", "late_stage_venture")[0]["facts"]
assert (f["round"], f["money"], f["stage"]) == ("Series C", "Venture", "Late stage venture")
for kind, stage, money in (("private_equity", "private_equity", "Private equity"), ("corporate_round", None, "Corporate"),
                           ("series_unknown", None, "Venture, series not known"),
                           ("debt_financing", "late_stage_venture", "Debt")):
    f = a_fake(kind, stage)[0]["facts"]
    assert "round" not in f and f["money"] == money
assert a_fake("series_unknown")[0]["facts"].get("stage") is None
# an acquired company, and the debt of a company that is not a venture one
for kind, stage in (("corporate_round", "m_and_a"), ("series_b", "m_and_a"), ("debt_financing", None),
                    ("debt_financing", "ipo"), ("debt_financing", "private_equity"), ("grant", "seed")):
    assert a_fake(kind, stage)[0] is None


class Server:
    """A fake server: the answer of each method, and the calls it saw."""
    def __init__(self, opening, status=200, headers=None):
        self.opening, self.status, self.headers, self.calls = opening, status, headers or {}, []

    def fetch(self, url, body=None, headers=None, tries=3, **_):
        sent = json.loads(body)
        self.calls.append((sent["method"], headers, tries))
        if sent["method"] == "initialize":
            return find_answer(url, self.status, self.opening, self.headers)
        if sent["method"].startswith("notifications/"):
            return find_answer(url, 202, "", {})
        return find_answer(url, 200, json.dumps(OK), {})


def find_answer(url, status, body, headers):
    from tommos_module.tools import Answer
    return Answer(url, status, body, headers)


def run(server):
    find.fetch = server.fetch
    return find.call_crunchbase("cb_search_query", {})


INIT = json.dumps({"jsonrpc": "2.0", "id": 0, "result": {"protocolVersion": "2025-03-26"}})
# a server that keeps a session: opened, told, and its headers stand on the one charged call, tried once
for opening in (INIT, "event: message\ndata: " + INIT + "\n\n"):
    s = Server(opening, headers={"Mcp-Session-Id": "fictional"})
    assert run(s)[1] == 7
    assert [c[0] for c in s.calls] == ["initialize", "notifications/initialized", "tools/call"]
    assert s.calls[2][1]["mcp-session-id"] == "fictional" and s.calls[2][1]["mcp-protocol-version"] == "2025-03-26"
    assert all(c[2] == 1 and "authorization" not in {h.lower() for h in c[1]} for c in s.calls)
# a server that does not want the opening is still called, once
for status, opening in ((400, "no"), (404, ""), (405, ""), (200, json.dumps({"error": {"message": "unknown method"}}))):
    s = Server(opening, status)
    assert run(s)[1] == 7 and [c[0] for c in s.calls] == ["initialize", "tools/call"]
# no access, a rate limit or a server that is down: no search is made
for status in (401, 403, 429, 503):
    s = Server("", status)
    try:
        run(s)
    except RuntimeError as e:
        assert str(status) in str(e)
    else:
        raise AssertionError(f"{status} was read as an opening")
    assert [c[0] for c in s.calls] == ["initialize"]

# the most a run may use, as the manifest says it: every field filled, and the identifier Crunchbase adds
with open(os.path.join(HERE, "manifest.json"), encoding="utf-8") as f:
    said = json.load(f)["integration_use"]
assert said == [{"integration": find.INTEGRATION, "most_per_run": find.MAX_ROWS * (len(find.FIELDS) + 1) * 10}]
print("ok")
