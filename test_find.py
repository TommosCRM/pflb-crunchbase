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
assert find.why_not_software(["Banking", "Financial Services"], "Debt financing")
assert find.why_not_software(["Artificial Intelligence (AI)"], "Debt financing") is None
assert find.why_not_software(["Drones", "Machine Learning"]) and find.why_not_software([]) is None
print("ok")
