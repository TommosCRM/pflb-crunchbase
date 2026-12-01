# Crunchbase — a Tommos module

Software companies in the United States and Europe with a funding round newly added to Crunchbase, $10M and more raised
in total. Each record is a company by its domain. It stands beside the free module `pflb-startups-scaleups`; they share
the segment and the keys of the facts.

## The facts

| Fact | Label | From |
| --- | --- | --- |
| `round` | Round | `investment_type`, in words |
| `amount` | Amount | `money_raised`, in US dollars; left out when not disclosed, never 0 |
| `announced` | Announced | `announced_on` |
| `total_raised` | Total raised | `funded_organization_funding_total`, in US dollars |

A round with no day, no name or no total is left out, with its reason in the log.

## How it works

One `cb_search_query` a run on the Crunchbase MCP server (`mcp.crunchbase.com`), no model. The cursor is the moment
Crunchbase added the last round it read (`created_at`), so a round added days late is not lost. Read oldest first, at
most `MAX_ROWS` a run. A call is tried once, since it costs data tokens. Any refusal (expired access, data tokens
exhausted) fails the run, so the cursor does not move. The industries of the company decide whether it is software.

## The integration it needs

`integration.json` names it: `crunchbase`, one call of `cb_search_query` a run, no write. The manifest of version 1 has no
field for an integration, so it stands in a file of its own; it moves to the manifest when Tommos has one. The module
holds no token and names no secret. Until Tommos puts the access on the call, a run answers with the words «the
integration gives no access», so **keep it off a schedule**. On a computer, `CRUNCHBASE_ACCESS_TOKEN` in the environment
is put on the call.

A run opens an MCP session first (`initialize`, `notifications/initialized`) and then makes the one search. A server that
wants no session is called without. Opening is not a tool call, so no charge is expected; that is not yet measured.

## What a run costs

Measured on 1 Dec 2026, through an assistant, not by this module: one search of 33 rounds took about 3,570 data tokens,
about 108 a round. A full run of 100 rounds is then about 10,800, the most a run can cost. With about 33 rounds a day,
two runs a day and the overlap of `OVERLAP_HOURS`, a month is an estimated 100,000 to 130,000. Each run writes the number
Crunchbase reports in its log.

## The query and the mapping

Collection `funding_rounds`, oldest `created_at` first, at most `MAX_ROWS`.

| Predicate | Value |
| --- | --- |
| `created_at` from | the cursor less `OVERLAP_HOURS`; `FIRST_RUN_DAYS` back on the first run |
| `announced_on` from | `MAX_AGE_DAYS` back |
| `funded_organization_location` | `LOCATIONS` |
| `funded_organization_funding_total` from | `MIN_TOTAL_USD` |
| `investment_type` | the keys of `ROUNDS` |

| Field of Crunchbase | Field of the record |
| --- | --- |
| `investment_type` | fact `round` |
| `money_raised.value_usd` | fact `amount`, left out when blank |
| `announced_on` | fact `announced`, the date of the evidence |
| `funded_organization_funding_total.value_usd` | fact `total_raised` |
| `funded_organization_website` | `domain` |
| `funded_organization_identifier` | `name` |
| `funded_organization_location` (the country) | `country` |
| `funded_organization_description` | the quote of the evidence |
| `funded_organization_categories` | the choice of software, not kept |
| `created_at`, `uuid` | the cursor |

## Data

The examples and tests hold invented companies only. No answer of Crunchbase stands in this repository.

## Develop

```sh
npm install
pip install -r requirements.txt
npx tommos-module check . --entry find.py
python3 test_find.py
```
