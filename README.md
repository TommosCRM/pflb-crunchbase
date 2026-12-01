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

## Access

`call_crunchbase` is the one place that signs in. Today it reads a short-lived access token from the secret
`CRUNCHBASE_ACCESS_TOKEN`, for debugging. It is to be replaced by the workspace's connection when Tommos has one.

## Data

The examples and tests hold invented companies only. No answer of Crunchbase stands in this repository.

## Develop

```sh
npm install
pip install -r requirements.txt
npx tommos-module check . --entry find.py
python3 test_find.py
```
