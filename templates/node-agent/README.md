# Node agent: one file, no framework

A support agent in one file (`index.ts`, about 100 lines) for people who don't use Next.js. It looks up an order and sends one email into a local outbox. Argentic runs the loop and keeps the agent's context accurate over long runs. Stop it with **Ctrl-C** mid-run and start it again to check the handler is safe to repeat: the outbox still has one email. Then it checks the run against Argentic's proof of what ran.

The tools are Vercel AI SDK `tool()` objects. [Argentic](https://getargentic.com/docs) runs the loop and keeps the journal. Your code carries out each action. For the web app version, see [`../support-agent`](../support-agent/).

## Run it

You need Node 22 or newer, an Argentic API key (https://getargentic.com/platform, under Keys) and a key for the model you choose. Argentic has no default model: you name one with its provider (or an https address for any OpenAI-compatible endpoint), and its id.

```
npm install
export ARGENTIC_API_KEY=aek_...
export MODEL_KEY=...
export ARGENTIC_MODEL_PROVIDER=...     # or ARGENTIC_MODEL_BASE_URL=https://...
export ARGENTIC_MODEL_ID=...
npm start
```

fish:

```
set -x ARGENTIC_API_KEY aek_...
set -x MODEL_KEY ...
set -x ARGENTIC_MODEL_PROVIDER ...     # or ARGENTIC_MODEL_BASE_URL https://...
set -x ARGENTIC_MODEL_ID ...
npm start
```

Or copy `.env.example` and load it however you like. Nothing reads `.env` by itself.

1. Run it and wait for `lookup_order` to finish. `send_email` takes about two and a half seconds, because the sandbox "provider" is slow on purpose.
2. Press Ctrl-C while `send_email` is working. The message has already left, and the run has not heard back yet.
3. Run `npm start` again from the same folder. It continues the same run: finished actions are skipped, `send_email` runs again with the same key, and the provider says it already has it.
4. The end of the output counts the lines in `.agent/outbox.jsonl` (1), then replays each wake against the journal (`all match`) and prints a link to the run in the dashboard.

Don't want to race the keyboard? `npm run kill-demo` starts a new run and stops the process for you after two actions. `--fresh` starts over.

## What to know

- A cut-off action runs again on resume. It is safe because every action carries a stable key (`<agent>:<seq>`, passed to your tool as `toolCallId`) and the "provider" keeps one message per key. A real provider has to dedupe by key too; Resend takes an `Idempotency-Key` header. A tool with no way to dedupe can still send twice.
- State is in `./.agent` (the run id, the ledger of finished actions, the outbox). Delete it or pass `--fresh` for a new run.
- `send_email` lists its properties shortest name first. Argentic can store a run's tools as jsonb, which sorts keys that way; listing them in that order keeps the replay check matching either way.
- This shows the handoff and proof of what ran. It is a short task, so it does not show accuracy over days; the [research](https://getargentic.com/research) does.

MIT · [Argentic docs](https://getargentic.com/docs) · [AI SDK guide](https://getargentic.com/docs/frameworks/ai-sdk)
