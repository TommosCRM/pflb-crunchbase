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
assert (f["round"], f["money"], f["stage"]) == ("Series C", "Venture", "Series C")     # the stage is a series, never Crunchbase's own
for kind, stage, money in (("private_equity", "private_equity", "Private equity"), ("corporate_round", None, "Corporate"),
                           ("series_unknown", None, "Venture, series not known"),
                           ("debt_financing", "late_stage_venture", "Debt")):
    f = a_fake(kind, stage)[0]["facts"]
    assert "round" not in f and "stage" not in f and f["money"] == money     # no series named, so no stage here
# the line «what» says what the sum is, and has no day
WHAT = {"series_c": "New Series C, $26M", "seed": "New Seed, $26M", "series_unknown": "New round, $26M",
        "private_equity": "New private equity, $26M", "corporate_round": "New corporate round, $26M",
        "convertible_note": "New convertible note, $26M", "debt_financing": "New debt, $26M",
        "undisclosed": "New round of a kind not disclosed, $26M"}
for kind, said in WHAT.items():
    got = a_fake(kind, "late_stage_venture", money_raised={"value_usd": 26000000})[0]["evidence"][0]
    assert got["what"] == said and got["date"] == "2026-11-30", (kind, got["what"])
    assert a_fake(kind, "late_stage_venture", money_raised=None)[0]["evidence"][0]["what"] == \
        said.split(",")[0] + ", amount not disclosed", kind
assert a_fake("series_unknown", None, money_raised={"value_usd": 40000000})[0]["evidence"][0]["what"] == "New round, $40M"
assert a_fake("debt_financing", "late_stage_venture", money_raised={"value_usd": 125000000})[0]["evidence"][0]["what"] == "New debt, $125M"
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

# the last series a source names
R = [("2026-03-01", "seed"), ("2026-06-01", "series_a"), ("2026-09-01", "series_b")]
assert find.the_stage(R) == "Series B" and find.the_stage([]) is None and find.the_stage([("2026-09-01", "debt_financing")]) is None
assert find.the_stage(R + [("2026-10-01", "debt_financing")]) == "Series B"                       # only debt after it
assert find.the_stage(R + [("2026-10-01", "series_unknown")]) == "After Series B"                 # an unnamed round after it
assert find.the_stage(R + [("2026-10-01", "debt_financing"), ("2026-11-01", "private_equity")]) == "After Series B"
assert find.the_stage(R + [("2026-10-01", "corporate_round")]) == "After Series B"
assert find.the_stage([("2026-03-01", "seed"), ("2026-04-01", "series_unknown")]) == "After Seed"
assert find.the_stage([("2026-03-01", "pre_seed"), ("2026-04-01", "series_unknown")]) == "After Pre-seed"
assert find.the_stage([("2026-03-01", "series_unknown"), ("2026-04-01", "debt_financing")]) is None   # nobody guesses
assert find.the_stage(R + [("2026-10-01", "convertible_note")]) is None and find.the_stage(R + [("2026-10-01", "undisclosed")]) is None
assert find.the_stage(R + [("2026-09-01", "series_unknown")]) == "Series B"                       # the same day is not after
assert find.the_stage([("2026-09-01", "series_a"), ("2026-09-01", "series_b")]) == "Series B"
assert find.the_stage(R, cut_at="2026-03-01") == "Series B" and find.the_stage(R, cut_at="2026-09-01") is None   # the rounds after it may be cut off


# the second search: one a run, for the companies whose newest round names no series
def a_row(uid, org, ref, kind, day, created="2026-11-30T01:00:00Z", total=40000000, **more):
    return {"uuid": uid, "url": "https://www.crunchbase.com/funding_round/" + uid, "properties": {
        "created_at": created, "announced_on": day, "investment_type": kind,
        "funded_organization_identifier": {"value": org, "uuid": ref, "permalink": org.lower()},
        "funded_organization_funding_total": {"value_usd": total}, "money_raised": {"value_usd": 9000000},
        "funded_organization_website": {"value": f"https://{org.lower()}.example"},
        "funded_organization_categories": [{"value": "Software"}],
        "funded_organization_description": "Invented.", "funded_organization_funding_stage": "late_stage_venture", **more}}


def an_earlier(uid, ref, kind, day):
    return {"uuid": uid, "properties": {"announced_on": day, "investment_type": kind,
                                         "funded_organization_identifier": {"value": ref, "uuid": ref}}}


class Said:
    def __init__(self):
        self.lines = []

    def __getattr__(self, kind):
        return lambda *a: self.lines.append((kind, *a))


class Searches:
    """A fake Crunchbase: the first search answers `first`, the second `second` (or a refusal); the calls it saw."""
    def __init__(self, first, second, count=None, refuse_second=False):
        self.first, self.second, self.count, self.refuse, self.asked = first, second, count, refuse_second, []

    def fetch(self, url, body=None, **_):
        sent = json.loads(body)
        if sent["method"] != "tools/call":
            return find_answer(url, 404, "", {})
        args = sent["params"]["arguments"]
        self.asked.append(args)
        second = args["limit"] == find.STAGE_ROWS
        if second and self.refuse:
            return find_answer(url, 503, "", {})
        rows = self.second if second else self.first
        got = {"count": self.count if second and self.count is not None else len(rows), "entities": rows}
        return find_answer(url, 200, json.dumps({"jsonrpc": "2.0", "id": 1, "result": {
            "structuredContent": got, "_meta": {"cb/data_tokens": {"consumed": 9}}}}), {})


def go(first, second, **kw):
    s = Searches(first, second, **kw)
    find.fetch, find.log = s.fetch, Said()
    out = find.find({"now": "2026-12-01T10:00:00Z", "cursor": None})
    return s, {r["domain"]: r["facts"] for r in out["records"]}, find.log.lines


FIRST = [
    a_row("a1", "Alpha", "ref-a", "debt_financing", "2026-11-28"),                 # debt after a Series C
    a_row("b1", "Bravo", "ref-b", "series_unknown", "2026-11-28"),                 # an unnamed round after a Seed
    a_row("c1", "Charlie", "ref-c", "series_unknown", "2026-11-28"),               # no series ever named
    a_row("d1", "Delta", "ref-d", "series_b", "2026-11-28"),                       # names its own series
    a_row("e1", "Echo", "ref-e", "series_unknown", "2026-11-28"),                  # a Series A, then an unnamed round, then debt
    a_row("e2", "Echo", "ref-e", "debt_financing", "2026-11-29"),
]
EARLIER = [
    an_earlier("a1", "ref-a", "debt_financing", "2026-11-28"), an_earlier("a0", "ref-a", "series_c", "2026-05-01"),
    an_earlier("b1", "ref-b", "series_unknown", "2026-11-28"), an_earlier("b0", "ref-b", "seed", "2026-01-10"),
    an_earlier("c1", "ref-c", "series_unknown", "2026-11-28"), an_earlier("c0", "ref-c", "debt_financing", "2026-02-01"),
    an_earlier("e0", "ref-e", "series_a", "2026-03-01"), an_earlier("e1", "ref-e", "series_unknown", "2026-11-28"),
    an_earlier("e2", "ref-e", "debt_financing", "2026-11-29"),
]
s, got, said = go(FIRST, EARLIER)
assert [got[d].get("stage") for d in ("alpha.example", "bravo.example", "charlie.example", "delta.example", "echo.example")] == \
    ["Series C", "After Seed", None, "Series B", "After Series A"]
assert len(s.asked) == 2 and s.asked[1]["field_ids"] == find.STAGE_FIELDS and s.asked[1]["limit"] == find.STAGE_ROWS
ask = {p["field_id"]: p["values"] for p in s.asked[1]["predicates"]}
assert ask["funded_organization_identifier"] == ["ref-a", "ref-b", "ref-c", "ref-e"], ask     # not Delta: it names its series
assert ask["investment_type"] == find.KINDS and s.asked[1]["order"] == [{"field_id": "announced_on", "sort": "desc"}]
assert ("read", "Crunchbase data tokens spent on the stage", 9) in said
# nobody needs it, nobody is asked
s, got, said = go([FIRST[3]], [])
assert len(s.asked) == 1 and got["delta.example"]["stage"] == "Series B"
# the second search fails: the records stay, without a stage, and the log says so
s, got, said = go(FIRST, EARLIER, refuse_second=True)
assert len(got) == 5 and [d for d in got if "stage" in got[d]] == ["delta.example"]
assert any(k == "warning" and "search of the stage failed" in m for k, m, *_ in said), said
# no time left: no second search
find.fetch, find.log = Searches(FIRST, EARLIER).fetch, Said()
assert find.the_stages({"alpha.example": "ref-a"}, {}, lambda: 100) == {} and find.log.lines[-1][0] == "warning"
# a long list is cut at its oldest rounds: a series older than the cut stands for nothing
cut = [e for e in EARLIER if e["properties"]["announced_on"] >= "2026-03-01"]       # the Seed of Bravo is cut; the day of Echo's Series A is the oldest read
s, got, said = go(FIRST, cut, count=len(cut) + 3)
assert got["alpha.example"]["stage"] == "Series C" and "stage" not in got["bravo.example"] and "stage" not in got["echo.example"]
assert any(k == "warning" and "cut" in m for k, m, *_ in said)
# a company Crunchbase gave no identifier for is not asked about
no_ref = a_row("z1", "Zulu", None, "debt_financing", "2026-11-28"); no_ref["properties"]["funded_organization_identifier"] = {"value": "Zulu"}
s, got, said = go([no_ref], [])
assert len(s.asked) == 1 and "stage" not in got["zulu.example"]

# no uuid: the permalink is what the company is asked for by, and found by
by_link = {"uuid": "y0", "properties": {"announced_on": "2026-02-01", "investment_type": "series_b",
                                        "funded_organization_identifier": {"value": "Yankee", "permalink": "yankee"}}}
s, got, said = go([a_row("y1", "Yankee", None, "debt_financing", "2026-11-28")], [by_link])
assert got["yankee.example"]["stage"] == "Series B"
assert {p["field_id"]: p["values"] for p in s.asked[1]["predicates"]}["funded_organization_identifier"] == ["yankee"]

# the most a run may use, as the manifest says it: both searches full, every field filled, and the identifier Crunchbase adds
with open(os.path.join(HERE, "manifest.json"), encoding="utf-8") as f:
    manifest = json.load(f)
most = find.MAX_ROWS * (len(find.FIELDS) + 1) * find.TOKENS_A_FIELD + find.STAGE_ROWS * (len(find.STAGE_FIELDS) + 1) * find.TOKENS_A_FIELD
assert manifest["integration_use"] == [{"integration": find.INTEGRATION, "most_per_run": most}] and most <= 12000
assert find.RUN_LIMIT_S == manifest["time_limit_seconds"]
assert [x["key"] for x in manifest["facts"]] == ["round", "amount", "announced", "total_raised", "money", "stage"]
print("ok")
