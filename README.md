# Argentic plugins

[Argentic](https://getargentic.com/docs) is an engine that keeps long-running agents accurate for hours and days: the prompt stays bounded, and older facts stay usable. This repo has the skills and the optional connector that let your coding assistant integrate Argentic into your app, then manage your API keys and see usage.

On a 14-day simulated shift it scored 0.83 over the whole run, from 0.82 on day 1 to 0.90 on day 14, with the lowest day at 0.73. [Day-by-day results](#results-over-multi-day-shifts) are below, caveats included. If your agent gets worse after many tokens, that is the problem the engine is for. [How it compares with Lossless Claw, Hindsight, Mem0 and Letta](https://getargentic.com/blog/my-agent-gets-worse-over-long-runs/), read from each one's own docs.

This repo holds only manifests, skills, MCP settings and small client adapters. The engine is not in it.

Start with the [prompt below](#ask-your-agent-to-do-it): your coding agent connects the MCP server, then wires Argentic into your agent's loop. There is one MCP, `https://getargentic.com/mcp`. You sign in with your Argentic account and pick an organization. Sign-in is CIMD only: there is no client ID or secret to get from Argentic and no API key to paste into the app. The MCP reads your agents' runs and proof and manages API keys and shows usage. It cannot wake an agent, resume a run or run a model: your own app wakes your agents.

## Results over multi-day shifts

These are OpenHaulBench `longshift` runs. An agent works several simulated days in a small shop's back office: a 12-hour shift at 60 events an hour each day, with tools, noise and empty nights between. Questions on later days are about things it was told on earlier days, and a fixed program with no model in it grades every answer. The benchmark is hard, so these scores are not comparable with easy, self-graded recall tests that report near-perfect results.

### 14-day run, accuracy by day

Argentic engine 0.116.4, Claude Haiku 5.5, 200K-token window, seed 20261217, 2,989 questions. Whole run 0.83; lowest day 0.73; day 1 0.82, day 14 0.90. Full write-up: [https://getargentic.com/research/argentic-0-116-4-14-day-200k-window-nov29/](https://getargentic.com/research/argentic-0-116-4-14-day-200k-window-nov29/).

| Day | Questions | Score |
|---|---|---|
| 1 | 663 | 0.82 |
| 2 | 187 | 0.84 |
| 3 | 187 | 0.87 |
| 4 | 186 | 0.73 |
| 5 | 174 | 0.82 |
| 6 | 178 | 0.82 |
| 7 | 183 | 0.78 |
| 8 | 177 | 0.82 |
| 9 | 176 | 0.77 |
| 10 | 178 | 0.86 |
| 11 | 174 | 0.87 |
| 12 | 177 | 0.87 |
| 13 | 173 | 0.87 |
| 14 | 176 | 0.90 |

Score by how long before the question the answer was told (same 14-day run):

| Fact age | same day | 1 day | 2 days | 3-6 days | 7+ days |
|---|---|---|---|---|---|
| Questions | 1402 | 500 | 314 | 559 | 214 |
| Score | 0.85 | 0.85 | 0.81 | 0.81 | 0.73 |

Facts told seven or more days earlier scored lower than newer ones: 0.73 on 214 questions, from one run.

### 5-day run, Argentic next to Letta

Same shift for both, same model (Claude Haiku 5.5), same 200K-token window, seed 20261217, 1,401 questions. Argentic engine 0.116.4 against letta-code 0.34.67 at its stock compaction and memory. Full write-up: [https://getargentic.com/research/argentic-0-116-4-5-day-200k-window-nov28/](https://getargentic.com/research/argentic-0-116-4-5-day-200k-window-nov28/).

| Score by day | Day 1 | Day 2 | Day 3 | Day 4 | Day 5 | Whole run |
|---|---|---|---|---|---|---|
| Argentic 0.116.4 | 0.88 | 0.83 | 0.84 | 0.83 | 0.88 | 0.86 |
| Letta (letta-code 0.34.67) | 0.93 | 0.85 | 0.79 | 0.78 | not finished | not scored |

| Score by fact age | Same day | 24-48 h | 48-72 h | 72-107 h |
|---|---|---|---|---|
| Questions | 963 | 214 | 112 | 112 |
| Argentic 0.116.4 | 0.88 | 0.83 | 0.79 | 0.83 |
| Letta (letta-code 0.34.67) | 0.89 | 0.76 | 0.58 | 0.46 |

Letta scores higher than Argentic on days 1 and 2 and on same-day questions. Argentic scores higher on facts told one to four days earlier, for example 0.79 against 0.58 at 48-72 hours. Letta's run stopped at 94% of the shift, so it has no day 5 and no whole-run score.

Claude Agent SDK with memory (claude-agent-sdk 0.3.329, file tools and auto memory) ran only the single 12-hour shift at a 100K-token window and scored 0.62 on 663 questions. Those are the same questions as day 1 of the 5-day run, where Argentic scored 0.88 at a 200K-token window, so the conditions differ.

### Caveats

- One run per entry. Identical Argentic runs on a five-day shift have differed by up to 0.09 pooled, so small gaps are noise.
- Argentic wrote and runs OpenHaulBench and is also an entry. The grader is deterministic and every run's rows are published.
- Seed 20261217 had been run 14 times through earlier Argentic engines before 0.116.4. A run on a fresh seed is not published yet.
- Only Argentic ran the 14-day shift, so no rival has a 14-day score.
- Argentic's lowest question kind is contradictions caught (0.02 on the 5-day run, 0.00 on the 14-day run).
- Days 4, 7 and 9 of the 14-day run fell below 0.80.

## Try it

To run your own agent, start with the [TypeScript client](adapters/typescript/README.md#use) or the [quickstart](https://getargentic.com/docs/quickstart/). You need an Argentic API key from https://getargentic.com/platform and a model key.

To test Argentic against a plain loop on a scripted scenario, use [`@argentic-ai/check`](check/README.md). It runs scripted scenarios (a shop shift, a coordinator day and longshift ship with it; you can add your own) on your own keys, scores both arms with code, and stops at a spend cap you set. It needs an Argentic key and a model key.

`npx @argentic-ai/client demo` was removed in client 0.2.0. Runnable refund-agent examples for each framework live in [`examples/`](examples/).

## Optional: the connector

Once your app is integrated, add the connector so your assistant can manage keys, usage and runs.

## Claude Code

```
claude plugin marketplace add Argentic-AI/argentic-plugins
claude plugin install argentic@argentic
```

Then run `/mcp` and sign in to `argentic`.

MCP only, no plugin:

```
claude mcp add --transport http argentic https://getargentic.com/mcp
```

Then run `/mcp` to sign in.

## claude.ai and Claude Projects

Customize, Connectors, Add custom connector, URL `https://getargentic.com/mcp`. Sign in and pick your organization. Disconnect any time in your Argentic settings.

For the skills: Customize, Plugins, the + next to Personal plugins, Add marketplace, From a repository, `Argentic-AI/argentic-plugins`.

## Cursor

Once the listing is live, search for Argentic in the Cursor marketplace. Until then, add the MCP by hand in `~/.cursor/mcp.json`:

```
{"mcpServers": {"argentic": {"url": "https://getargentic.com/mcp"}}}
```

Cursor opens the sign-in when you enable the server.

## Codex

```
codex plugin marketplace add Argentic-AI/argentic-plugins
```

That adds the skills. Add the MCP to `~/.codex/config.toml`:

```
[mcp_servers.argentic]
url = "https://getargentic.com/mcp"
```

Sign in with `codex mcp login argentic`.

## Without the MCP

The HTTP API still works on its own: `POST /v1/agents/{agent}/wake` and the other routes take an API key (`aek_...`, created by the `create_api_key` tool or in the dashboard) as `Authorization: Bearer`, plus `X-Model-Key` to wake. Your app makes that call, never the MCP. See the [docs](https://getargentic.com/docs).

## Bring your tools

Already have tools written for the Vercel AI SDK, Mastra, LangChain / LangGraph, Pydantic AI or the OpenAI Agents SDK? Bring your tools, your prompt and your model key. Argentic runs the loop and replaces your framework's. [`adapters/`](adapters/) has one small tool converter per framework (TypeScript: `npm i @argentic-ai/client`; Python: `argentic-ai`, coming to PyPI, until then `pip install` it from this repo as [`adapters/python`](adapters/python/README.md) describes), and [`examples/`](examples/) has a runnable refund agent for each, plus one with no framework at all. To try Argentic with nothing to write, see [Try it](#try-it); the Python package still has `python -m argentic_ai demo`.

## Ask your agent to do it

Paste this into Claude Code, Codex, Cursor, Windsurf or any coding agent, in your app's folder. It adds the Argentic MCP server and you sign in in your browser. Your agent then makes an API key for the project, writes it to `.env` after making sure that file is git-ignored, and follows the server's `setup_argentic` guide to move your agent's loop onto Argentic. Argentic runs your agent, not your coding session. The steps live in the server, so they can improve without a new prompt. If your agent can't sign in to a remote server, make a key in [the dashboard](https://getargentic.com/platform/) and set `ARGENTIC_API_KEY` in your environment first; the prompt falls back to that.

```
Add Argentic to my app.

1. Add the Argentic MCP server to this coding agent, as a remote HTTP server at https://getargentic.com/mcp, in whichever way this agent adds one, and sign in through the browser. If this agent can't sign in to a remote server, or the sign-in is refused, use https://api.getargentic.com/mcp instead, with the header "Authorization: Bearer" followed by the value of the environment variable ARGENTIC_API_KEY, read from my environment. Exact config for each client: https://getargentic.com/docs/mcp.md
2. Call the setup_argentic tool.
3. Follow what it returns.

Never ask me to paste a key into this chat.
```

## What is in the plugin

- `argentic` skill: how to build on the API and describe it accurately.
- `argentic-setup` skill: connects the server, then follows its `setup_argentic` guide to integrate your app.
- `argentic-quickstart` skill: add Argentic to your own project, with keys in `.env`, and run one small test call.
- `argentic-status` skill: list your agents and their latest runs. Read only.
- `argentic-fix` skill: find why a run stopped, then tell you what your app should do next.
- `argentic` MCP server, signed in with your Argentic account.
  - Account tools: `get_account`, `list_api_keys`, `create_api_key`, `revoke_api_key`, `get_usage`, `set_spend_limit`.
  - Run tools, read only: `argentic_wakes`, `argentic_wake_get`, `argentic_replay`, and `get_run_links` where it is switched on. They run no model and spend nothing.
  - `set_spend_limit` needs an owner or admin. Other tools work as far as your role allows.

MIT licensed.
