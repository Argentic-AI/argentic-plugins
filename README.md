# Argentic plugins

[Argentic](https://getargentic.com/docs) (getargentic.com) is an engine that keeps AI agents right for hours while prompt size is bounded. This repo has the skills and the optional connector that let your coding assistant integrate Argentic into your app, then manage your API keys, usage and budget.

If your agent runs out of context and gets worse after many tokens, that is the problem the engine is for. [How it compares with Lossless Claw, Hindsight, Mem0 and Letta](https://getargentic.com/blog/my-agent-gets-worse-over-long-runs/), read from each one's own docs.

This repo holds only manifests, skills, MCP settings and small client adapters. The engine is not in it.

Start with the [prompt below](#ask-your-agent-to-do-it): your coding agent connects the MCP server, then wires Argentic into your agent's loop. There is one MCP, `https://getargentic.com/mcp`. You sign in with your Argentic account and pick an organization. Sign-in is CIMD only: there is no client ID or secret to get from Argentic and no API key to paste into the app. The MCP reads your agents' runs and proof and manages API keys, usage and budget. It cannot wake an agent, resume a run or run a model: your own app wakes your agents.

## Try it

To run your own agent, start with the [TypeScript client](adapters/typescript/README.md#use) or the [quickstart](https://getargentic.com/docs/quickstart/). You need an Argentic API key from https://getargentic.com/platform and a model key.

To test Argentic against a plain loop on a scripted scenario, use [`@argentic-ai/check`](check/README.md). It runs scripted scenarios (a shop shift, a coordinator day and longshift ship with it; you can add your own) on your own keys, scores both arms with code, and stops at a spend cap you set. It needs an Argentic key and a model key.

`npx @argentic-ai/client demo` was removed in client 0.2.0. The kill-and-resume refund story still lives in [`examples/`](examples/).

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

- `argentic` skill: how to build on the API without wasting money or claiming features that do not exist.
- `argentic-setup` skill: connects the server, then follows its `setup_argentic` guide to integrate your app.
- `argentic-quickstart` skill: add Argentic to your own project, with keys in `.env`, and run one small test call.
- `argentic-status` skill: list your agents and which runs got cut off. Read only.
- `argentic-fix` skill: find why a run stopped, then tell you what your app should do (resume it, or raise a limit with your say-so).
- `argentic` MCP server, signed in with your Argentic account.
  - Account tools: `get_account`, `list_api_keys`, `create_api_key`, `revoke_api_key`, `get_usage`, `set_budget`.
  - Run tools, read only: `argentic_wakes`, `argentic_wake_get`, `argentic_replay`, and `get_run_links` where it is switched on. They run no model and spend nothing.
  - `set_budget` needs an owner or admin. Other tools work as far as your role allows.

MIT licensed.
