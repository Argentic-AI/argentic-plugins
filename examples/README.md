# Examples

Argentic runs your agent's loop and keeps its context accurate over long runs. You keep your framework's tool definitions and system prompt; Argentic calls the model and hands each tool call back to your code as an action with a stable `seq`. These examples use a short refund task to show the handoff. Every run comes with proof of what ran.

| Example | Framework | Language |
|---|---|---|
| [core](core/) | None: plain tools with a JSON schema | TypeScript and Python |
| [ai-sdk](ai-sdk/) | Vercel AI SDK `tool()` | TypeScript |
| [langchain](langchain/) | LangChain / LangGraph `@tool` | Python |
| [openai-agents](openai-agents/) | OpenAI Agents SDK `@function_tool` | Python |
| [mastra](mastra/) | Mastra `createTool()` | TypeScript |
| [pydantic-ai](pydantic-ai/) | Pydantic AI tool functions | Python |

All six tell the same story: refund an order, email the customer, close the ticket. The first run stops itself right after the refund so you can check your handlers are safe to run twice. The second run finishes the rest and checks each wake against the journal. Then you open the run timeline in the dashboard and press **Check** under **Proof of what ran**.

Want something to copy into your own project? [templates/node-agent](../templates/node-agent/) is one file on the published client, and [templates/support-agent](../templates/support-agent/) is a deployable Next.js support agent on the AI SDK with a sandbox inbox and a proof check.

Just want to run Argentic against a scripted scenario with nothing to write? See `npx @argentic-ai/check` in the [repo README](../README.md#try-it). The Python package still has `python -m argentic_ai demo` once installed. No framework? Start with [core](core/). The core files in [`../adapters`](../adapters/) work on their own: `run` (TypeScript) and `run` (Python) take plain tools with a JSON schema and a handler.

You need an Argentic API key from https://getargentic.com/platform and a model key. You name the model yourself; no model is chosen for you. Set `ARGENTIC_MODEL_ID` and either `ARGENTIC_MODEL_PROVIDER` (a named endpoint) or `ARGENTIC_MODEL_BASE_URL` (any public https OpenAI-compatible endpoint).

## Settings

Each example reads these from the environment:

| Variable | Needed | What it is |
|---|---|---|
| `ARGENTIC_API_KEY` | yes | Your Argentic API key (`aek_...`). The docs call the same key `AEK_KEY`. |
| `MODEL_KEY` | yes | Your model provider's key, sent as `X-Model-Key`. Argentic never stores it. |
| `ARGENTIC_CRASH_AFTER` | no | Stop the process after this many actions, to check your handlers are safe to repeat. |
| `ARGENTIC_MODEL_ID`, `ARGENTIC_MODEL_PROVIDER` or `ARGENTIC_MODEL_BASE_URL` | yes | Your model. Give a provider name or a base URL, not both. |
| `ARGENTIC_PRICE_IN`, `ARGENTIC_PRICE_OUT` | no | Dollars per million tokens. Only a spend limit (`limits.max_usd`) needs them. |
| `ARGENTIC_BASE_URL` | no | The API address. Leave it unset to use the production API. |
| `ARGENTIC_DASHBOARD_URL` | no | Where the final "open the run timeline" line points. |

If a run stops with `provider_rate_limited`, your provider is rate limiting you. Wait half a minute and run the same command again: it picks up where it stopped.
