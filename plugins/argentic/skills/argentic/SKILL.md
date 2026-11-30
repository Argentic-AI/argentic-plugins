---
name: argentic
description: Use when building, testing or debugging something that runs agents on the Argentic Engine API (wake an agent, read its memory, declare its tools, scheduled wakes, spend limits), or when argentic_* MCP tools are available.
---

# Building on Argentic

Argentic is the engine that runs the agent you built for hours, on a model you choose and your own model key. It manages the agent's context for you, so the prompt stays bounded and the agent keeps its memory between calls. Resuming a run that was cut off is one supporting feature, not what Argentic is for; don't describe it to the user as a durable-execution or crash-recovery product. You send a message to an agent id. You get a reply back, plus what it did and what it cost.

Full reference: https://getargentic.com/docs

## The MCP tools

One MCP, `argentic`, signed in with the user's Argentic account and an organization. It has account tools (`get_account`, `list_api_keys`, `create_api_key`, `revoke_api_key`, `get_usage`, `set_spend_limit`) and these read-only agent tools, which map one to one onto the REST routes. The MCP cannot wake an agent or run a model: the user's app does that over the REST API (`POST /v1/agents/{agent}/wake`):

| tool | what it does | spends money |
|---|---|---|
| `argentic_agents` | list your agents, with open and cut-off counts (where available) | no |
| `argentic_wakes`, `argentic_wake_get` | find wakes that never answered, read one wake | no |
| `argentic_replay` | check a run's proof: the journal still reproduces what the model was shown | no |

Three more skills: `argentic-quickstart` adds Argentic to a project, `argentic-status` shows what your agents did, `argentic-fix` finds why a run stopped.

Account questions (usage, budget, API keys) use the account tools. To run an agent, the user's app calls `POST /v1/agents/{agent}/wake` and the other routes directly with `Authorization: Bearer aek_...` (an API key from `create_api_key` or the dashboard) and, for wakes, `X-Model-Key: <provider key>`.

## Rules that matter

- The agent id is the memory. The same id keeps the same memory, and different ids never see each other. One id per end user, project or task is the usual shape. Ids are 1 to 64 letters, digits, `-` or `_`.
- Every wake costs real money on the user's model key. Prices are optional: only a spend limit (`max_usd`, or one the organization set) counts dollars, so with no limit leave `model.prices` out, and with one pass the model's prices in dollars per million tokens (or the call is refused with `prices_required`). Each call carries roughly 2,500 to 5,000 prompt tokens of engine overhead, so one-word test calls are not free.
- The model key never goes in a message or a tool argument, and never through the MCP, which carries none. It travels in the `X-Model-Key` header of the app's own wake call. If a wake says `model_key_required`, the app is not sending it.
- An agent runs one call at a time. A second call while it is running returns `status: "queued"` (HTTP 409 on REST) with `retry_after` seconds. Wait that long and send it again.
- The agent decides what to remember. It records with built-in tools (`decide`, `supersede`, `plan`, `plan_close`, `recall` and a few more; they show up in `tool_calls.names`). To see what it kept, open the agent in the dashboard (Runs) or read `GET /v1/agents/{agent}/memory`; the MCP no longer has a memory tool. Do not assume a fact was stored because you said it.

## Statuses

`done` finished. `queued` another call is running. `spend_cap` or `budget_cap` a limit stopped it and the work so far is kept. `turn_cap` ran out of turns. `error` the model call failed (the reply says why). A cap stops the run and keeps its work. To go on, someone raises the budget and the run is resumed. Ask the human before you raise it.

Errors come back as `{ error, detail }`. The ones you will meet: `unauthorized` (sign in again via `/mcp`), `rate_limited` (wait `retry_after`), `bad_request` (read `detail`), `bad_model` and `model_key_rejected` (the provider refused; nothing was spent), `payment_required`.

## Your own tools

An agent can call tools you declare. Nothing on Argentic's side calls your systems: each call is recorded and returned in `actions`, and your app carries it out. The agent is told it will not see the result in that run.

Send `tools` with each wake, or store them once with `PUT /v1/agents/{agent}/tools` (not an MCP tool; a wake that sends no `tools` uses the stored ones). Limits: at most 8 tools, names `[a-z][a-z0-9_]*` up to 40 characters, parameters a flat object schema with string, number, integer, boolean or array properties. Do not reuse a built-in name.

The loop: wake, read `actions`, do them, wake again with what happened.

## Send only what is new

Argentic keeps the agent's history. Each wake call carries only what happened since the last one: the user's new message, or what your tools returned. Do not paste earlier messages or the agent's replies back in, and do not send a transcript. The agent already has them, and every copy lands in its journal a second time. A call that repeats an earlier message or reply is refused with `history_resent` before anything runs, and costs nothing. If you see it, send the new event alone.

## When a call does not answer

Every wake is recorded before it runs. If a wake times out, the connection drops or it stops on a cap:

1. Retry safely by sending the same `idempotency_key` on the wake call. The retry does not add the message twice, and repeats the stored answer if the wake finished.
2. Or look: `argentic_wakes` with `state: "open"` lists wakes that are not done (`interrupted` means the process died).
3. `POST /v1/agents/{agent}/resume` (from the app, not the MCP) continues the latest open wake without adding its message again. It needs the model key again. Anything you send, such as a higher `max_usd`, replaces what the wake had.

What resume does: a tool call that already finished is not run again. A tool call that was cut off is requested again once, so if your side effects matter, de-duplicate on the action's `seq`. A model call that was lost is asked again and charged at its estimate. If another run still holds the agent you get `queued`; a run that died holds it for up to two minutes.

## Proof

The journal is the append-only record of what the agent did. It holds what your messages and your tools' outputs held, so treat it as your own data. Read it in the dashboard or at `GET /v1/agents/{agent}/journal`; the MCP does not offer it. `argentic_replay` re-renders each turn's prompt and compares it with the hash recorded when the model was called: `match: true` means the journal still reproduces that prompt byte for byte. It does not re-run the model or call your tools. A downloadable journal file with a SHA-256 hash chain exists as `GET /v1/agents/{agent}/journal/bundle` (not an MCP tool, it can be 4 MB). The chain shows the file was not edited after the fact; it is not signed, so it is not proof to a third party.

## Scheduled work

Agents do not wake themselves, and Argentic keeps no clock. The app does the scheduling: it sends `schedule: true` on `POST /v1/agents/{agent}/wake` so the agent may put a time on a plan, reads `wake_at` from every answer (the time the agent next wants waking, or null), and at that time wakes the agent with `fire_due: true`. A `fire_due` wake with nothing due costs nothing. This is REST only; the MCP wake tools leave `schedule` off, so the agent is told not to promise reminders.

## Do not claim

Check https://getargentic.com/docs for the current list. There is no streaming. Do not say the journal is signed or tamper-proof, and do not say a replay re-ran the model. Say what a call actually returned.
