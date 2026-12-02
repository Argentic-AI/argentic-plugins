# Argentic + Vercel AI SDK: refund demo

Argentic runs the loop and keeps the agent's context accurate over long runs. Your AI SDK `tool()` definitions carry over. This example moves a small refund task onto Argentic and opens the proof of what ran.

The agent refunds an order, emails the customer, and closes the ticket. Each tool writes a line to `outbox.jsonl` so you can see that nothing happened twice.

## Quickstart (under 10 minutes)

Get the code first. The example imports the adapter from `../../adapters`, so clone the whole repo:

```bash
git clone https://github.com/Argentic-AI/argentic-plugins
cd argentic-plugins/examples/ai-sdk
```

1. Get an Argentic API key at https://getargentic.com/platform
2. Get a key for the model provider you want to use, and pick the model.
3. Export them (bash or zsh):

   ```bash
   export ARGENTIC_API_KEY=aek_...
   export MODEL_KEY=...                       # your provider's key
   export ARGENTIC_MODEL_PROVIDER=openai       # or ARGENTIC_MODEL_BASE_URL=https://... (any OpenAI-compatible endpoint)
   export ARGENTIC_MODEL_ID=...
   ```

   fish:

   ```fish
   set -x ARGENTIC_API_KEY aek_...
   set -x MODEL_KEY ...
   set -x ARGENTIC_MODEL_PROVIDER openai
   set -x ARGENTIC_MODEL_ID ...
   ```

4. Install (Node 22+):

   ```bash
   npm install
   ```

5. Run it:

   ```bash
   npm start
   ```

   You will see the refund, email and ticket steps, then a one-line summary. The script also replays each wake and prints the outbox counts: one line per tool.

6. Open the link the run prints (`https://getargentic.com/platform/runs/<agent>/<run>/`). It is the run, in your dashboard. Under **Proof of what ran**, press **Check**: it compares each turn's recorded prompt with what the model was sent. **Re-run** does the same for the engine's own decisions. Both are free.

Use `npm start -- --fresh` to start over with a new agent.

## Other models

You always name the model: `ARGENTIC_MODEL_ID`, plus `ARGENTIC_MODEL_PROVIDER` (a named endpoint) or `ARGENTIC_MODEL_BASE_URL` (any public https OpenAI-compatible endpoint). Put your provider's key in `MODEL_KEY`.

## Tests

```bash
npm test
```

Runs offline against an in-process fake server: each tool executed once, a rerun that repeats nothing, and the replay check. It also covers a 409 and a 503 along the way.

## Honest limit

Delivery is at-least-once. If the process is interrupted while an action is running, before its result is saved to the local ledger, that action can run again. The tools here dedupe on the `toolCallId` the adapter passes in, which is stable for each action. Do the same in your own handlers.
