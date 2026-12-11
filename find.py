"""Funded software companies from Crunchbase, for a Tommos workspace.

One search of the Crunchbase MCP server per run, no model. Each record is a company (by its domain) that has a funding
round newly added to Crunchbase; its facts are the round's name, its amount, its day and the total of all its rounds.
"""
import json
import time
from datetime import datetime, timedelta, timezone

from tommos_module import ContractError, a_date, a_domain, a_prospect, fetch, log, the_cursor

# ----------------------------------------------------------------------------- knobs
LOCATIONS = ["united-states", "europe"]     # Crunchbase permalinks; the United Kingdom is in «europe»
MIN_TOTAL_USD = 10_000_000                  # the company's rounds in total, not this round alone
FIRST_RUN_DAYS = 7                          # how far back (by the day Crunchbase added the round) the first run looks
OVERLAP_HOURS = 2                           # re-read before the cursor, for a round Crunchbase indexed late
MAX_AGE_DAYS = 60                           # a round announced earlier than this is history, not news
MAX_ROWS = 70                               # rows of the search of one run, at most 120 data tokens each
STAGE_ROWS = 90                             # rows of the second search of a run, at most 40 data tokens each
TOKENS_A_FIELD = 10                         # what Crunchbase charges for a filled field of a row
# integration_use is the most one run may spend, both searches full (the test holds the manifest to it)
RUN_LIMIT_S = 120                           # time_limit_seconds of the manifest
SEEN_KEPT = 400                             # ids of rounds kept in the cursor

INTEGRATION = "crunchbase"                  # the integration of the workspace this module needs (manifest)
ENDPOINT = "https://mcp.crunchbase.com"
PROTOCOL = "2025-06-18"                     # the MCP version asked for; the server names the one it speaks
CALL_TIMEOUT_S = 75                         # with 15 s each for the two calls that open a session: under the 120 s
FIELDS = ["created_at", "announced_on", "investment_type", "money_raised", "funded_organization_funding_total",
          "funded_organization_identifier", "funded_organization_website", "funded_organization_description",
          "funded_organization_categories", "funded_organization_location",
          "funded_organization_funding_stage"]
# The second search needs only these: the day and the kind of a round, and whose it is (Crunchbase adds the identifier).
STAGE_FIELDS = ["announced_on", "investment_type", "funded_organization_identifier"]

# A name of a round: the stage by its order, as the company announces it. Nothing else is one.
SERIES = {
    "pre_seed": "Pre-seed", "seed": "Seed", "series_a": "Series A", "series_b": "Series B", "series_c": "Series C",
    "series_d": "Series D", "series_e": "Series E", "series_f": "Series F", "series_g": "Series G",
    "series_h": "Series H", "series_i": "Series I", "series_j": "Series J",
}
# The money when Crunchbase names no series: (the fact «money», what the evidence calls it after «New»).
OTHER_MONEY = {
    "series_unknown": ("Venture, series not known", "round"),
    "private_equity": ("Private equity", "private equity"),
    "corporate_round": ("Corporate", "corporate round"),
    "convertible_note": ("Convertible note", "convertible note"),
    "debt_financing": ("Debt", "debt"),
    "undisclosed": ("Not disclosed", "round of a kind not disclosed"),
}
KINDS = [*SERIES, *OTHER_MONEY]
DEBT_OR_PE = {"debt_financing", "private_equity"}
# After a named series, an unnamed round of these kinds is equity: the stage is «After <series>».
EQUITY_WITHOUT_A_NAME = {"series_unknown", "private_equity", "corporate_round"}
VENTURE = {"seed", "early_stage_venture", "late_stage_venture"}

# A company is kept for a clear software industry; a soft one (AI, analytics) does not outweigh a hardware one.
STRONG = {"software", "saas", "enterprise software", "fintech", "payments", "mobile payments", "cloud computing",
          "cloud infrastructure", "cloud security", "cyber security", "developer tools", "developer platform",
          "developer apis", "e-commerce", "e-commerce platforms", "marketplace", "mobile apps", "apps", "trading platform",
          "insurtech", "cryptocurrency", "crm", "database", "web apps", "platform as a service (paas)", "ai infrastructure",
          "agentic ai", "legal tech", "consumer software", "financial exchanges", "ticketing", "video streaming"}
SOFT = {"artificial intelligence (ai)", "machine learning", "generative ai", "analytics", "information technology",
        "internet", "information services", "data governance"}
HARD = {"biotechnology", "biopharma", "pharmaceutical", "therapeutics", "medical device", "medical", "life science",
        "manufacturing", "industrial manufacturing", "robotics", "aerospace", "military", "drones", "energy",
        "renewable energy", "battery", "semiconductor", "hardware", "electronics", "advanced materials", "agriculture",
        "food and beverage", "real estate", "construction", "electric vehicle", "space travel", "mining"}

# The word «Software» alone does not outweigh these: such a company sells medicine or science, with software inside.
BIO = {"biotechnology", "biopharma", "pharmaceutical", "therapeutics", "life science"}
# A shop has debt as any trade has: these words alone do not make a debt or a private equity round one of software.
TRADE = {"e-commerce", "e-commerce platforms", "marketplace", "ticketing"}

TWO_PART = {"co.uk", "org.uk", "com.au", "co.nz", "com.br", "co.il", "com.tr", "co.in", "com.sg", "co.za"}
NOT_A_SITE = {"linkedin.com", "facebook.com", "twitter.com", "x.com", "instagram.com", "medium.com", "notion.site",
              "linktr.ee", "github.com", "youtube.com", "apps.apple.com", "play.google.com", "mysite.ai"}
COUNTRY = {
    "United States": "US", "United Kingdom": "GB", "Ireland": "IE", "France": "FR", "Germany": "DE", "Spain": "ES",
    "Portugal": "PT", "Italy": "IT", "The Netherlands": "NL", "Belgium": "BE", "Luxembourg": "LU", "Switzerland": "CH",
    "Austria": "AT", "Denmark": "DK", "Sweden": "SE", "Norway": "NO", "Finland": "FI", "Iceland": "IS", "Estonia": "EE",
    "Latvia": "LV", "Lithuania": "LT", "Poland": "PL", "Czech Republic": "CZ", "Slovakia": "SK", "Hungary": "HU",
    "Romania": "RO", "Bulgaria": "BG", "Greece": "GR", "Croatia": "HR", "Slovenia": "SI", "Serbia": "RS",
    "Ukraine": "UA", "Malta": "MT", "Cyprus": "CY",
}


# ----------------------------------------------------------------------------- Crunchbase
def call_crunchbase(tool, arguments, timeout_s=CALL_TIMEOUT_S):
    """One call of a Crunchbase MCP tool: the answer of the tool and the data tokens it took (None when not said).

    The module holds no sign-in and sends no authorization header: Tommos puts the access of the workspace's integration
    (manifest, «integrations») on each call to this host, outside the sandbox.
    """
    # tries=1: a call that was charged and lost must not be charged again by a retry
    body = {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": tool, "arguments": arguments}}
    a = post(body, open_session(), timeout_s)
    if not a.ok:
        raise RuntimeError(f"Crunchbase answered {a.status}")
    return read_answer(a.text())


def post(body, session=None, timeout_s=15):
    headers = {"content-type": "application/json", "accept": "application/json, text/event-stream", **(session or {})}
    a = fetch(ENDPOINT, method="POST", body=json.dumps(body).encode(), tries=1, timeout_s=timeout_s, headers=headers)
    if a.status in (401, 403):
        raise RuntimeError(f"Crunchbase answered {a.status}: the integration «{INTEGRATION}» gives no access to this run")
    return a


def open_session():
    """The headers the server wants on the next call, {} when it keeps no session. Opening is not a tool call, so no
    charge is expected. A server that does not want it (400, 404, 405, or an answer that opens nothing) is called
    without; a server that refuses access, limits the rate or is down ends the run before the search."""
    a = post({"jsonrpc": "2.0", "id": 0, "method": "initialize", "params": {
        "protocolVersion": PROTOCOL, "capabilities": {}, "clientInfo": {"name": "tommos-module", "version": "0"}}})
    if a.status not in (200, 400, 404, 405):
        raise RuntimeError(f"Crunchbase answered {a.status} to the opening of the session")
    result = (messages(a.text()) or [{}])[-1].get("result") if a.ok else None
    version = result.get("protocolVersion") if isinstance(result, dict) else None
    if not version:
        return {}
    session = {"mcp-protocol-version": str(version)}
    sid = next((v for k, v in a.headers.items() if k.lower() == "mcp-session-id"), None)
    if sid:
        session["mcp-session-id"] = sid
    post({"jsonrpc": "2.0", "method": "notifications/initialized"}, session)
    return session


def messages(text):
    """The JSON-RPC answers of a body, plain JSON or an event stream; [] when there is none."""
    parts = [text] if text.lstrip().startswith("{") else \
        ["\n".join(line[5:] for line in event.splitlines() if line.startswith("data:"))
         for event in text.replace("\r\n", "\n").split("\n\n")]
    out = []
    for part in parts:
        try:
            got = json.loads(part)
        except ValueError:
            continue
        if isinstance(got, dict) and ("result" in got or "error" in got):
            out.append(got)
    return out


def read_answer(text):
    """The payload of an MCP answer, from plain JSON or from an event stream. An error is raised, never read as empty."""
    found = messages(text)
    if not found:
        raise RuntimeError("Crunchbase's answer could not be read")
    msg = found[-1]
    if msg.get("error"):
        raise RuntimeError(f"Crunchbase refused the call: {str(msg['error'].get('message', ''))[:300]}")
    result = msg.get("result") or {}
    meta = (result.get("_meta") or {}).get("cb/data_tokens") or {}
    words = " ".join(c.get("text", "") for c in result.get("content") or [] if isinstance(c, dict))
    if result.get("isError"):
        raise RuntimeError(f"Crunchbase refused the search: {words[:300]}")
    payload = result.get("structuredContent")
    if not isinstance(payload, dict):
        try:
            payload = json.loads(words)
        except ValueError:
            raise RuntimeError("Crunchbase's answer holds no data")
    if not isinstance(payload.get("entities"), list):
        payload = payload.get("result") if isinstance(payload.get("result"), dict) else payload
    if not isinstance(payload.get("entities"), list):
        raise RuntimeError(f"Crunchbase's answer holds no rounds: {json.dumps(payload)[:200]}")
    return payload, meta.get("consumed")


def the_search(since, announced_from):
    """The arguments of the one search: rounds Crunchbase added from `since`, oldest first, so a long list waits for
    the next run instead of being lost."""
    return {
        "collection_id": "funding_rounds",
        "field_ids": FIELDS,
        "predicates": [
            {"field_id": "created_at", "operator_id": "gte", "values": [since]},
            {"field_id": "announced_on", "operator_id": "gte", "values": [announced_from]},
            {"field_id": "funded_organization_location", "operator_id": "includes", "values": LOCATIONS},
            {"field_id": "funded_organization_funding_total", "operator_id": "gte", "values": [MIN_TOTAL_USD]},
            {"field_id": "investment_type", "operator_id": "includes", "values": KINDS},
        ],
        "order": [{"field_id": "created_at", "sort": "asc"}],
        "limit": MAX_ROWS,
    }


def the_stage_search(refs):
    """The arguments of the second search: the earlier rounds of the companies whose newest round names no series,
    newest first, so a long list loses its oldest rounds and never the rounds that decide."""
    return {
        "collection_id": "funding_rounds",
        "field_ids": STAGE_FIELDS,
        "predicates": [
            {"field_id": "funded_organization_identifier", "operator_id": "includes", "values": refs},
            {"field_id": "investment_type", "operator_id": "includes", "values": KINDS},
        ],
        "order": [{"field_id": "announced_on", "sort": "desc"}],
        "limit": STAGE_ROWS,
    }


def the_stage(rounds, cut_at=None):
    """The last series that the rounds name: «Series C»; «After Series C» when a round of equity with no name came
    later; None when no series is named, when a round of a kind we cannot read as debt or equity came later, or when
    the rounds after it may be among those cut off (cut_at: the oldest day that was read). Never a guess."""
    named = [(day, kind) for day, kind in rounds if kind in SERIES]
    if not named:
        return None
    day, kind = max(named, key=lambda r: (r[0], list(SERIES).index(r[1])))
    if cut_at and day <= cut_at:
        return None
    later = {k for d, k in rounds if d > day}
    if later & EQUITY_WITHOUT_A_NAME:
        return f"After {SERIES[kind]}"
    return None if later - {"debt_financing"} else SERIES[kind]


def a_ref(identifier):
    """What Crunchbase calls a company by, for the second search: its uuid, else its permalink."""
    if not isinstance(identifier, dict):
        return None
    return identifier.get("uuid") or identifier.get("permalink") or None


def the_stages(companies, rounds_of, since_clock):
    """{domain: stage} for the companies whose newest round names no series; {} when the search is not made or fails
    (the records then stay, without a stage, and the log says why). companies: {domain: ref}."""
    refs = sorted({r for r in companies.values() if r})
    for domain, ref in companies.items():
        if not ref:
            log.skipped(domain, "no stage: Crunchbase gave no identifier to ask for its earlier rounds")
    if not refs:
        return {}
    room = RUN_LIMIT_S - 10 - 30 - (since_clock())    # 10 s to spare, 30 s for the two calls that open a session
    if room < 10:
        log.warning("no time left for the search of the stage; the records stay without it")
        return {}
    try:
        payload, tokens = call_crunchbase("cb_search_query", the_stage_search(refs), min(CALL_TIMEOUT_S, room))
    except RuntimeError as err:
        log.warning(f"the search of the stage failed ({err}); the records stay without it")
        return {}
    rows = payload["entities"]
    log.read("Crunchbase earlier rounds, for the stage", len(rows))
    if tokens is not None:
        log.read("Crunchbase data tokens spent on the stage", int(tokens))
    count = payload.get("count")
    cut = count > len(rows) if isinstance(count, int) else len(rows) >= STAGE_ROWS
    days = [a_date((e.get("properties") or {}).get("announced_on")) for e in rows]
    cut_at = min((d for d in days if d), default=None) if cut else None
    if cut:
        log.warning(f"the search of the stage was cut at {STAGE_ROWS} rounds: a stage stands only when no cut round can change it")
    found = {}      # ref -> {round id: (day, kind)}
    for e, day in zip(rows, days):
        p = e.get("properties") or {}
        ident = p.get("funded_organization_identifier")
        keys = {ident.get("uuid"), ident.get("permalink")} - {None} if isinstance(ident, dict) else set()
        for key in keys:
            found.setdefault(key, {})[e.get("uuid") or id(e)] = (day, p.get("investment_type"))
    out = {}
    for domain, ref in companies.items():
        pool = {**found.get(ref, {}), **rounds_of[domain]}
        stage = the_stage([r for r in pool.values() if r[0]], cut_at)
        if stage:
            out[domain] = stage
    return out


# ----------------------------------------------------------------------------- one round -> facts
def _value(v):
    return v.get("value") if isinstance(v, dict) else v


def money(v):
    """{amount, currency} in US dollars, as Crunchbase converts it; None when the sum is not disclosed (never 0)."""
    usd = v.get("value_usd") if isinstance(v, dict) else None
    return {"amount": int(round(usd)), "currency": "USD"} if usd and usd > 0 else None


def in_words(m):
    n = m["amount"]
    for size, letter in ((1e9, "B"), (1e6, "M"), (1e3, "K")):
        if n >= size:
            return f"${n / size:.1f}".rstrip("0").rstrip(".") + letter
    return f"${n}"


def the_site(link):
    host = a_domain(link)
    if not host:
        return None
    parts = host.split(".")
    keep = 3 if ".".join(parts[-2:]) in TWO_PART else 2
    root = ".".join(parts[-keep:])
    if root in NOT_A_SITE or host in NOT_A_SITE:
        return None
    return root


def why_not_software(names, kind=""):
    """None when the company's industries read as software; else the reason. No industries at all: kept, not judged,
    except for debt and private equity, which funds and banks take too."""
    have = {n.lower() for n in names}
    strong = have & STRONG
    if have & BIO and strong <= {"software"}:
        return f"not software: {', '.join(sorted(have & BIO)[:3])}"
    if strong and not (kind in DEBT_OR_PE and strong <= TRADE):
        return None
    if kind in DEBT_OR_PE and (have & HARD or not have & SOFT):
        return f"{OTHER_MONEY[kind][0].lower()} of a company with no clear software industry"
    if not have:
        return None
    hard = sorted(have & HARD)
    if hard:
        return f"not software: {', '.join(hard[:3])}"
    return None if have & SOFT else f"no software industry: {', '.join(sorted(have)[:3])}"


def a_round(entity):
    """(fields of a prospect, None) or (None, why it was left out)."""
    p = entity.get("properties") or {}
    name = _value(p.get("funded_organization_identifier"))
    if not name:
        return None, "the round names no company"
    day, kind = a_date(p.get("announced_on")), p.get("investment_type")
    total, stage = money(p.get("funded_organization_funding_total")), p.get("funded_organization_funding_stage")
    if not (day and kind in KINDS and total):
        return None, f"{name}: the day, the kind of the round or the total is missing"
    if stage == "m_and_a":
        return None, f"{name}: the company was acquired"
    if kind == "debt_financing" and stage not in VENTURE:
        return None, f"{name}: debt of a company with no venture stage"
    domain = the_site(_value(p.get("funded_organization_website")))
    if not domain:
        return None, f"{name}: no website of its own"
    why = why_not_software([c.get("value", "") for c in p.get("funded_organization_categories") or []], kind)
    if why:
        return None, f"{name}: {why}"
    sum_ = money(p.get("money_raised"))
    series = SERIES.get(kind)
    words, noun = ("Venture", series) if series else OTHER_MONEY[kind]
    what = f"New {noun}, " + (in_words(sum_) if sum_ else "amount not disclosed")     # the sum is this round's
    facts = {"announced": day, "total_raised": total, "money": words}
    if series:
        facts["round"] = facts["stage"] = series     # the stage is the last series the source names
    if sum_:
        facts["amount"] = sum_
    places = [x.get("value") for x in p.get("funded_organization_location") or [] if x.get("location_type") == "country"]
    about = (_value(p.get("funded_organization_description")) or "").strip()
    return dict(
        domain=domain, name=name,
        matched=f"a funded software company: {series or words}, {in_words(total)} raised in total (Crunchbase)"[:300],
        evidence=[dict(what=what, url=entity.get("url"), date=day, quote=about[:1000] or None)],
        segment="Startups & scaleups", facts=facts,
        country=next((COUNTRY[c] for c in places if c in COUNTRY), None),
    ), None


# ----------------------------------------------------------------------------- find
def find(context):
    began = time.monotonic()
    now = datetime.fromisoformat(context["now"].replace("Z", "+00:00"))
    cursor = the_cursor(context, {}) or {}
    seen = list(cursor.get("seen") or [])
    known = set(seen)
    last = cursor.get("created_to")
    overlap = timedelta(hours=0 if cursor.get("no_overlap") else OVERLAP_HOURS)
    start = (datetime.fromisoformat(last.replace("Z", "+00:00")) - overlap) if last \
        else now - timedelta(days=FIRST_RUN_DAYS)
    since = start.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    announced_from = (now - timedelta(days=MAX_AGE_DAYS)).date().isoformat()

    payload, tokens = call_crunchbase("cb_search_query", the_search(since, announced_from))
    rows = payload["entities"]
    log.read("Crunchbase funding rounds", len(rows))
    if tokens is not None:
        log.read("Crunchbase data tokens spent", int(tokens))
    count = payload.get("count")
    if isinstance(count, int) and count > len(rows):
        log.warning(f"{count} rounds match and {len(rows)} were read; the rest wait for the next run")

    by_domain, newest, fresh = {}, last, []
    rounds_of, ref_of = {}, {}      # per company: its rounds of this run (id -> day, kind), and what Crunchbase calls it
    for e in rows:
        made = (e.get("properties") or {}).get("created_at")
        if made and (newest is None or made > newest):
            newest = made
        rid = e.get("uuid")
        if not rid or rid in known:
            continue
        fresh.append(rid)
        known.add(rid)
        fields, why = a_round(e)
        if not fields:
            log.skipped(e.get("url") or rid, why)
            continue
        domain = fields["domain"]
        rounds_of.setdefault(domain, {})[rid] = (fields["facts"]["announced"], (e.get("properties") or {}).get("investment_type"))
        had = by_domain.get(domain)
        if not had or fields["facts"]["announced"] > had["facts"]["announced"]:   # the newer round gives the facts
            if had:
                fields["evidence"] += had["evidence"]
            by_domain[domain] = fields
            ref_of[domain] = a_ref((e.get("properties") or {}).get("funded_organization_identifier"))
        else:
            had["evidence"] += fields["evidence"]

    # The stage is the last series the source names: one second search a run, for the companies whose newest round
    # names none (a company with no named series gets no stage)
    needing = {d: ref_of[d] for d, f in by_domain.items() if "stage" not in f["facts"]}
    for domain, stage in the_stages(needing, rounds_of, lambda: time.monotonic() - began).items():
        by_domain[domain]["facts"]["stage"] = stage

    records = []
    for fields in by_domain.values():
        try:
            records.append(a_prospect(**fields))
        except ContractError as err:
            records.append(err.record)
    out = {"seen": (fresh + seen)[:SEEN_KEPT]}
    if newest:
        out["created_to"] = newest
    if len(rows) >= MAX_ROWS and not fresh:     # the overlap alone filled the run: step past it next time
        out["no_overlap"] = True
    return {"records": records, "cursor": out}
