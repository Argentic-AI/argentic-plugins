"""Argentic client and run. Standard library only, Python 3.10+.

Argentic runs the agent loop. Your code declares tools and carries out the
actions Argentic hands back. run keeps a small local ledger so a run
that is started again resumes without repeating a finished action.
"""
from __future__ import annotations

import warnings
import asyncio
import http.client
import inspect
import json
import math
import os
import re
import signal
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field, replace
from typing import Any, Callable, Mapping, TypedDict

__version__ = "0.4.0"

DEFAULT_BASE_URL = "https://api.getargentic.com"
BACKOFF = (1, 2, 4, 8)  # waits between the 5 tries on 5xx or network errors
MAX_QUEUED_WAITS = 60  # 409 "queued" answers waited out before giving up
TIMEOUT = 300.0  # seconds a socket may stay silent: a wake can run a long time, as with Node's fetch (300 s)


class ModelSpec(TypedDict, total=False):
    """The model a wake runs on. Give `provider` (a named endpoint) or `base_url` (any public https
    OpenAI-compatible endpoint on port 443), not both, plus `id`. `prices` (dollars per million
    tokens, under `in` and `out`) is optional: only a spend limit counts dollars. With `limits.max_usd`
    (or a limit your organization set) the call needs prices, yours or, for Anthropic's models on
    Anthropic's API, the list's, and is refused with `prices_required` without them. A call with no limit
    needs none. A free model declares 0 and 0."""

    provider: str
    base_url: str
    id: str
    prices: dict[str, float]


class Action(TypedDict, total=False):
    """One tool call the agent asked for. `seq` never changes, so it is safe to key on."""

    id: str | int
    tool: str
    args: dict[str, Any]
    seq: int


class RetryLater(Exception):
    """Raise from a tool when the outcome is not known yet and the same call is safe to try again
    (a network drop, a provider that is down). run does not write it to the ledger: the run
    stops, and running it again asks for the same action again with the same key."""


class ArgenticError(Exception):
    """A request failed in a way retrying will not fix.

    `status` is the HTTP status, or None when no answer came back. `body` is the parsed JSON error, if any.
    """

    def __init__(self, message: str, status: int | None = None, body: Any = None):
        super().__init__(message)
        self.status = status
        self.body = body


def _with_text(body: dict[str, Any], results: list[Mapping[str, Any]]) -> dict[str, Any]:
    """Without `results` the API reads them only from the message: a wake that has none says them in its text."""
    if "message" in body or body.get("fire_due"):
        return body
    return {**body, "message": "Results of the tools you asked for:\n" + json.dumps(list(results))}


def _refuses_results(e: ArgenticError) -> bool:
    """True for a 400 whose detail names `results`: a server that does not know the field yet (strict body validation)."""
    if e.status != 400 or not isinstance(e.body, dict) or e.body.get("detail") is None:
        return False
    detail = e.body["detail"]
    return "results" in (detail if isinstance(detail, str) else json.dumps(detail))


def hint_for(e: BaseException) -> str | None:
    """A next step for an error a first run tends to hit, or None. Examples print it instead of a traceback."""
    if not isinstance(e, ArgenticError):
        return None
    body = e.body if isinstance(e.body, dict) else {}
    code = body.get("error")
    # What the API said went wrong, in its own words: the hint names the fix, and this names the cause.
    detail = body.get("detail")
    said = "" if detail is None else f" The API said: {(detail if isinstance(detail, str) else json.dumps(detail))[:300]}"
    if e.status == 401:
        return "Check ARGENTIC_API_KEY. A key only works on the API it was made for, so if you set ARGENTIC_BASE_URL, make the key in that dashboard."
    if code == "model_key_required":
        return "No model key was sent. Set MODEL_KEY to the key your model provider gave you."
    if code == "model_key_rejected":
        return "Your model provider refused MODEL_KEY. Check it is a key for the provider in the error."
    if code == "bad_embed_key":
        return "The API cannot use EMBED_KEY as sent: EMBED_PROVIDER is cohere (the default) or bedrock, EMBED_REGION goes with bedrock only, and the key has no spaces. Unset EMBED_KEY to recall by words alone."
    if code == "bad_model":
        return "The model was refused. Check the provider name and the model id you gave: ARGENTIC_MODEL_PROVIDER or ARGENTIC_MODEL_BASE_URL, and ARGENTIC_MODEL_ID." + said
    if code == "prices_required":
        return "A spend limit (limits.max_usd, or one your organization set) counts dollars, so Argentic needs this model's prices, and it does not guess them. Set ARGENTIC_PRICE_IN and ARGENTIC_PRICE_OUT to its prices in dollars per million tokens, or give prices in the model you pass (a free model is 0 and 0), or take the limit off: a call with no limit needs no prices."
    if code == "idempotency_key_reused":
        return "This run id (the idempotency key) was already used for a different request. To retry, send the same request again. For a new event, or after changing the request, use a new run id."
    if code == "history_resent":
        return "Send only the new event. Argentic already holds what this agent said and did, so a task that repeats it is refused." + said
    if code == "bad_request" and "model.prices" in said:
        return "Prices are numbers, in dollars per million tokens, such as 0.25 (0 for a free model), not text." + said
    if e.status == 402:
        return "This organization has no agent steps left to run a wake. Open Billing in the dashboard at https://getargentic.com/platform/ to see what is left and add more."
    if e.status == 429:
        return "Too many requests a minute for this key. Wait for the time in the error and run the same command again."
    if e.status is None or e.status >= 500:
        return "The API did not answer. Run the same command again in a minute: it picks up where it stopped."
    return None


@dataclass
class WakeResponse:
    """What a wake answered. `raw` is the whole JSON body, for fields this class does not name."""

    status: str  # done, turn_cap, time_cap, spend_cap, budget_cap or error
    reply: str
    spent_usd: float
    turns: int
    wake_id: str
    actions: list[Action] = field(default_factory=list)
    replayed: bool = False  # True when the Idempotent-Replay header was set: this key was already answered
    raw: dict[str, Any] = field(default_factory=dict)
    resumed: bool | None = None  # True when the wake picked up a message the API had already recorded
    error: str | None = None  # why the model call failed, when status is "error"
    wake_at: str | None = None  # when the agent next wants waking (ISO 8601), or None; wake it then with fire_due=True


def model_from_env(env: Mapping[str, str] | None = None) -> ModelSpec:
    """The model from ARGENTIC_MODEL_ID plus ARGENTIC_MODEL_PROVIDER (a named endpoint) or
    ARGENTIC_MODEL_BASE_URL (any public https OpenAI-compatible endpoint), and, optionally, the prices in
    ARGENTIC_PRICE_IN and ARGENTIC_PRICE_OUT (dollars per million tokens; only a spend limit needs them).
    There is no default model: without ARGENTIC_MODEL_ID and one of the two it raises ValueError.
    A price is never guessed either: with neither price set the model carries no `prices` (the API then
    uses its own price if it has one for that model, and refuses the call only if a spend limit needs one), and one price
    without the other, or a price that is not a number, raises ValueError. A free model sets both to 0.
    ARGENTIC_BASE_URL is Argentic's own API, not the model's."""
    e = os.environ if env is None else env
    if not e.get("ARGENTIC_MODEL_ID"):
        raise ValueError("Set ARGENTIC_MODEL_ID to the model you want, with ARGENTIC_MODEL_PROVIDER or ARGENTIC_MODEL_BASE_URL.")
    provider, base_url = e.get("ARGENTIC_MODEL_PROVIDER"), e.get("ARGENTIC_MODEL_BASE_URL")
    if bool(provider) == bool(base_url):
        raise ValueError("Set exactly one of ARGENTIC_MODEL_PROVIDER (a named endpoint) and ARGENTIC_MODEL_BASE_URL (a public https OpenAI-compatible endpoint).")
    spec: ModelSpec = {"base_url": base_url} if base_url else {"provider": provider}  # type: ignore[typeddict-item]
    spec["id"] = e["ARGENTIC_MODEL_ID"]
    prices = _prices_from_env(e)
    if prices is not None:
        spec["prices"] = prices
    return spec


def _prices_from_env(e: Mapping[str, str]) -> dict[str, float] | None:
    """ARGENTIC_PRICE_IN and ARGENTIC_PRICE_OUT as numbers, or None when neither is set."""
    def read(name: str) -> float | None:
        raw = (e.get(name) or "").strip()
        if not raw:
            return None
        try:
            n = float(raw)
        except ValueError:
            n = -1.0
        if not math.isfinite(n) or n < 0:
            raise ValueError(f"{name} must be a number: the model's price in dollars per million tokens, such as 0.25 (0 for a free model). It is set to \"{raw}\".")
        return n
    price_in, price_out = read("ARGENTIC_PRICE_IN"), read("ARGENTIC_PRICE_OUT")
    if price_in is None and price_out is None:
        return None
    if price_in is None or price_out is None:
        missing = "ARGENTIC_PRICE_IN" if price_in is None else "ARGENTIC_PRICE_OUT"
        raise ValueError(f"Set both ARGENTIC_PRICE_IN and ARGENTIC_PRICE_OUT (dollars per million tokens, 0 for a free model): {missing} is not set.")
    return {"in": price_in, "out": price_out}


class Argentic:
    """A small client for the Argentic API.

    `api_key` defaults to ARGENTIC_API_KEY, `model_key` (sent as X-Model-Key) to MODEL_KEY, `embed_key` (sent as X-Embed-Key, so the
    agent's recall also finds what was said in other words; without one it recalls by words) to EMBED_KEY, `embed_provider` (`cohere`, the
    default, or `bedrock`) to EMBED_PROVIDER, `embed_region` (for `bedrock`) to EMBED_REGION, and `base_url` to
    ARGENTIC_BASE_URL, then to the production API. `timeout` is how long a socket may stay silent, in seconds.
    `backoff` lists the waits between retries of a 5xx or network failure, and `max_queued_waits` bounds
    the 409 "queued" retries.
    """

    def __init__(
        self,
        api_key: str | None = None,
        model_key: str | None = None,
        base_url: str | None = None,
        timeout: float = TIMEOUT,
        sleep: Callable[[float], None] = time.sleep,
        log: Callable[[str], None] = print,
        backoff: tuple[float, ...] = BACKOFF,
        max_queued_waits: int = MAX_QUEUED_WAITS,
        embed_key: str | None = None,
        embed_provider: str | None = None,
        embed_region: str | None = None,
    ):
        self.api_key = api_key or os.environ.get("ARGENTIC_API_KEY", "")
        self.model_key = model_key or os.environ.get("MODEL_KEY", "")
        key = embed_key or os.environ.get("EMBED_KEY", "")
        provider = embed_provider or os.environ.get("EMBED_PROVIDER", "")
        region = embed_region or os.environ.get("EMBED_REGION", "")
        self._embed = (
            {"X-Embed-Key": key, **({"X-Embed-Provider": provider} if provider else {}), **({"X-Embed-Region": region} if region else {})}
            if key
            else {}
        )
        self.base_url = (base_url or os.environ.get("ARGENTIC_BASE_URL") or DEFAULT_BASE_URL).rstrip("/")
        self.timeout = timeout
        self.backoff = tuple(backoff)
        self.max_queued_waits = max_queued_waits
        self._sleep = sleep
        self._log = log
        self._results_refused = False  # set once a server refuses `results` as an unknown field

    # One HTTP call. Returns (status, headers, parsed body). Never raises on HTTP errors.
    def _post(
        self, path: str, body: dict[str, Any] | None, headers: dict[str, str], method: str = "POST"
    ) -> tuple[int, Any, dict[str, Any]]:
        req = urllib.request.Request(
            self.base_url + path,
            data=None if body is None else json.dumps(body).encode(),
            method=method,
            headers={
                **({} if body is None else {"Content-Type": "application/json"}),
                "Authorization": f"Bearer {self.api_key}",
                "User-Agent": f"argentic-ai-python/{__version__}",
                **headers,
            },
        )
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as r:
                status, hdrs, raw = r.status, r.headers, r.read()
        except urllib.error.HTTPError as e:
            status, hdrs, raw = e.code, e.headers, e.read()
        try:
            data = json.loads(raw) if raw else {}
        except ValueError:
            data = {"error": raw.decode(errors="replace")[:200]}
        if not isinstance(data, dict):
            data = {"error": str(data)[:200]}
        return status, hdrs, data

    def _send(
        self, what: str, path: str, body: dict[str, Any] | None, headers: dict[str, str], method: str = "POST"
    ) -> tuple[Any, dict[str, Any]]:
        """POST (or `method`) until it answers 2xx, then return (headers, body). A queued (409) answer waits and resends, a 5xx or
        network error retries with backoff, and anything else raises ArgenticError."""
        failures = 0
        queued = 0
        while True:
            net: BaseException | None = None
            try:
                status, hdrs, data = self._post(path, body, headers, method)
            except (urllib.error.URLError, http.client.HTTPException, OSError) as e:  # TimeoutError is an OSError
                net = e
                status, hdrs, data = None, {}, {"error": str(e)}
            if status is not None and 200 <= status < 300:
                return hdrs, data
            if status == 409 and method == "POST":  # queued: wait, then send the SAME request with the SAME key
                queued += 1
                if queued > self.max_queued_waits:
                    raise ArgenticError(f"{what} stayed queued", status, data)
                retry_after = data.get("retry_after")
                wait = min(max(float(retry_after), 0.0), 5.0) if isinstance(retry_after, (int, float)) else 1.0
                self._sleep(wait)
                continue
            if status == 422 and data.get("error") == "idempotency_key_reused":
                raise ArgenticError(f"{what} failed: HTTP 422 idempotency_key_reused: this run id (the idempotency key) was already used for a different request. Send the same request again to retry, or use a new run id.", status, data)
            if status is None or status >= 500:  # 5xx or network: retry the same key with backoff
                said = f"HTTP {status}" if status is not None else f"no answer: {net}"
                if failures >= len(self.backoff):
                    raise ArgenticError(f"{what} failed after {failures + 1} tries ({said})", status, data)
                self._log(f"  {what} got {said}, retrying in {self.backoff[failures]}s with the same key")
                self._sleep(self.backoff[failures])
                failures += 1
                continue
            detail = data.get("detail")
            more = f": {detail if isinstance(detail, str) else json.dumps(detail)}" if detail is not None else ""
            raise ArgenticError(f"{what} failed: HTTP {status} {data.get('error', '')}{more}".strip(), status, data)

    def wake(
        self,
        agent: str,
        message: str | None = None,
        *,
        model: Mapping[str, Any],
        idempotency_key: str,
        system: str | None = None,
        tools: list[dict[str, Any]] | None = None,
        limits: Mapping[str, Any] | None = None,
        fire_due: bool = False,
        schedule: bool = False,
        memory: str | None = None,
        state: Mapping[str, Any] | None = None,
        tool_choice: str | Mapping[str, Any] | None = None,
        results: list[Mapping[str, Any]] | None = None,
    ) -> WakeResponse:
        """Wake an agent with a message, or with `fire_due=True` and no message for the plans that have fallen due (the
        API refuses both together). Every answer carries `wake_at` (`WakeResponse.wake_at`): when the agent next wants
        waking, or None. Argentic keeps no clock; your scheduler wakes the agent then with `fire_due=True`. `memory`
        picks one of the agent's memories. `state` is a dict of keys and JSON values your app holds (the signed-in user's plan, what is in their cart): an unchanged value costs nothing to send again, a changed one is journaled so the agent keeps it and can search for it, and `None` removes a key. It replaces `context`, which the API no longer takes. `schedule=True` lets the agent put a time on a plan. Safe to call again with the same key: a queued (409) answer waits and resends,
        a 5xx or network error retries with backoff, and a reused key with a different body raises.

        `results` is what your app's tools returned for the `actions` of the previous wake, as `{"seq": n, "result": ...}`
        entries (`seq` is the action's `seq`, `result` exactly what the tool returned). The API journals each as the real
        result of that call, and the agent reads it as that call's result, so no `message` is needed with it. Never with
        `fire_due`; at most 100 entries. A server that does not know the field yet answers 400 and names `results`: the
        same wake then goes out once more under the same key without it (with the results as the message text when there
        is no message), and this client leaves `results` out from then on."""
        body: dict[str, Any] = {"model": model}
        if message is not None:
            body["message"] = message
        if fire_due:
            body["fire_due"] = True
        if schedule:
            body["schedule"] = True  # the agent may put a time on a plan; the answer's wake_at says when
        if memory is not None:
            body["memory"] = memory
        if system:
            body["system"] = system
        if state:
            body["state"] = dict(state)  # keys and JSON values your app holds; a changed one is journaled, an unchanged one costs nothing, None removes a key
        if tools:
            body["tools"] = tools
        if tool_choice is not None:
            body["tool_choice"] = tool_choice  # "auto", "required" or {"type": "tool", "name": ...}
        if limits:
            body["limits"] = limits
        headers = {"Idempotency-Key": idempotency_key}
        if self.model_key:
            headers["X-Model-Key"] = self.model_key
        headers.update(self._embed)
        path = f"/v1/agents/{urllib.parse.quote(agent, safe='')}/wake"
        if results is not None and not self._results_refused:
            try:
                hdrs, data = self._send("wake", path, {**body, "results": list(results)}, headers)
            except ArgenticError as e:
                if not _refuses_results(e):
                    raise
                self._results_refused = True
                self._log("  the API does not take structured results yet; sending the message text only")
                hdrs, data = self._send("wake", path, _with_text(body, results), headers)
        else:
            hdrs, data = self._send("wake", path, body if results is None else _with_text(body, results), headers)
        return WakeResponse(
            status=data.get("status", ""),
            reply=data.get("reply") or "",
            spent_usd=float(data.get("spent_usd") or 0),
            turns=int(data.get("turns") or 0),
            wake_id=data.get("wake_id") or "",
            actions=data.get("actions") or [],
            replayed=str(hdrs.get("Idempotent-Replay", "")).lower() == "true",
            raw=data,
            resumed=data.get("resumed"),
            error=data.get("error"),
            wake_at=data.get("wake_at"),
        )

    def due(self, limit: int | None = None) -> list[dict[str, Any]]:
        """Plans past their wake_at, across this organization's agents: `{agent, memory, plan_id, text, wake_at}` each.
        Read only; costs nothing. For catching up after your scheduler was down; the normal path is the `wake_at` each
        wake answers."""
        q = "" if limit is None else f"?limit={int(limit)}"
        _, data = self._send("due", f"/v1/due{q}", None, {}, "GET")
        return data.get("due") or []

    def put_tools(self, agent: str, tools: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """Declare an agent's tools once (at most 32). A wake that sends no `tools` uses them; one that does uses those
        instead. Replaces what was stored; an empty list clears it. Returns the stored tools."""
        _, data = self._send("put_tools", f"/v1/agents/{urllib.parse.quote(agent, safe='')}/tools", {"tools": tools}, {}, "PUT")
        return data.get("tools") or []

    def get_tools(self, agent: str) -> list[dict[str, Any]]:
        """The tools stored for an agent with put_tools(), or an empty list."""
        _, data = self._send("get_tools", f"/v1/agents/{urllib.parse.quote(agent, safe='')}/tools", None, {}, "GET")
        return data.get("tools") or []

    def replay(self, agent: str, wake: str) -> dict[str, Any]:
        """Re-render a wake's prompts from the journal and compare them to what the model was shown. Spends nothing.

        The answer always has `turns`, `matched`, `mismatched` and `unverifiable` (turns with no recorded fingerprint)."""
        _, data = self._send("replay", f"/v1/agents/{urllib.parse.quote(agent, safe='')}/replay", {"wake": wake}, {})
        turns = data.get("turns") or []

        def count(match: bool | None) -> int:
            return sum(1 for t in turns if t.get("match") is match)

        return {
            **data,
            "turns": turns,
            "matched": data.get("matched", count(True)),
            "mismatched": data.get("mismatched", count(False)),
            "unverifiable": data.get("unverifiable", count(None)),
        }


def summarize_replay(result: dict[str, Any]) -> str:
    """One line: how many turns, and whether they match the recorded fingerprints."""
    turns = result.get("turns") or []
    differ = [str(t.get("turn_seq")) for t in turns if t.get("match") is False]
    unchecked = sum(1 for t in turns if t.get("match") is None)
    if differ:
        return f"{len(turns)} turns, differ at turn {', '.join(differ)}"
    if unchecked:
        return f"{len(turns)} turns, {len(turns) - unchecked} match, {unchecked} could not be checked"
    return f"{len(turns)} turn{'' if len(turns) == 1 else 's'}, all match"


# ---- the run loop ---------------------------------------------------------

@dataclass
class Tool:
    """A tool the agent may call. `parameters` is a JSON schema. `execute` may be a plain function or an async one."""

    name: str
    description: str
    parameters: dict[str, Any]
    execute: Callable[[dict[str, Any], "ToolContext"], Any]
    once_per: str | None = None
    """A business-operation key such as `refund:{order_id}`. Each `{name}` is filled in from the call's arguments, and
    Argentic refuses a second call that produces the same key, in this wake or any later one, whatever else the model
    writes. Every `{name}` must be a required string, number, integer or boolean parameter of this tool."""


@dataclass
class ToolContext:
    seq: int
    idempotency_key: str  # f"{agent}:{seq}": use it to make a handler safe to repeat


@dataclass
class RunResult:
    reply: str
    wakes: list[str]
    steps: int
    status: str  # the last wake's status, or "max_steps" when no wake ran
    spent_usd: float
    wake_at: str | None = None  # when the agent next wants waking (ISO 8601), or None; needs schedule=True. Wake it then with run(fire_due=True)


class Ledger:
    """Results of finished actions, keyed by f"{agent}:{seq}", in a local JSON file saved atomically.
    Also wakes that stopped at their turn or time limit with actions to run. The file has the same shape
    as the TypeScript client's, so either client can resume a run the other started.

    A missing file starts an empty ledger. A file that cannot be read or parsed is set aside as `<path>.corrupt` and
    `on_corrupt` is told (default: a line on stderr), because an empty ledger means finished actions may run again."""

    def __init__(self, path: str | None = None, on_corrupt: Callable[[str], None] | None = None):
        self.path = path
        self.entries: dict[str, Any] = {}
        self.wakes: dict[str, Any] = {}
        if path is None:  # in memory only: nothing is read or written
            return
        warn = on_corrupt or (lambda m: print(m, file=sys.stderr))
        try:
            with open(path) as f:
                text = f.read()
        except FileNotFoundError:
            return
        except OSError as e:
            warn(f"argentic: cannot read the ledger {path} ({e}); starting empty, so finished actions may run again")
            return
        try:
            saved = json.loads(text)
            if not isinstance(saved, dict):
                raise ValueError("not a JSON object")
        except ValueError as e:
            kept = ""
            try:
                os.replace(path, f"{path}.corrupt")
                kept = f", the old file is kept as {path}.corrupt"
            except OSError:
                pass
            warn(f"argentic: the ledger {path} is not valid ({e}); starting empty, so finished actions may run again{kept}")
            return
        if isinstance(saved.get("entries"), dict):
            self.entries = saved["entries"]
            self.wakes = saved.get("wakes") or {}
        else:  # a flat file, as this package wrote it before 0.1.4
            self.wakes = saved.pop("_wakes", None) or {}
            self.entries = saved

    def get(self, key: str) -> Any | None:
        return self.entries.get(key)

    def get_wake(self, key: str) -> dict[str, Any] | None:
        return self.wakes.get(key)

    def put_wake(self, key: str, wake: dict[str, Any]) -> None:
        self.wakes[key] = wake
        self._save()

    def put(self, key: str, entry: dict[str, Any]) -> None:
        self.entries[key] = entry
        self._save()

    def _save(self) -> None:
        if self.path is None:
            return
        d = os.path.dirname(os.path.abspath(self.path))
        os.makedirs(d, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=d, prefix=".argentic-ledger-", suffix=".tmp")
        try:
            with os.fdopen(fd, "w") as f:
                json.dump({"entries": self.entries, "wakes": self.wakes} if self.wakes else {"entries": self.entries}, f, indent=2)
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp, self.path)
        except BaseException:
            if os.path.exists(tmp):
                os.unlink(tmp)
            raise


def _kill_self() -> None:
    os.kill(os.getpid(), signal.SIGKILL)


def _key_part(s: str) -> str:
    return re.sub(r"[^A-Za-z0-9_.:-]", "-", s)


def _settle(value: Any) -> Any:
    """A handler may be async: run it to its result, on a thread of its own if an event loop is already running."""
    if not inspect.isawaitable(value):
        return value

    async def wait() -> Any:
        return await value

    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return asyncio.run(wait())
    with ThreadPoolExecutor(max_workers=1) as pool:
        return pool.submit(asyncio.run, wait()).result()


# A wake stopped by its turn or time limit leaves the agent mid-task. Its actions have not been
# answered, so the next wake sends their results and the agent carries on from there with them,
# instead of the same key resuming it blind.
_CARRIES_ON = ("turn_cap", "time_cap")


def _is_nested(schema: dict[str, Any] | None) -> bool:
    """True when a top-level property is an object, or an array of objects (anything but plain scalars)."""
    flat = ("string", "number", "integer", "boolean")
    for prop in ((schema or {}).get("properties") or {}).values():
        if not isinstance(prop, dict):
            continue
        if prop.get("type") == "object" or "properties" in prop:
            return True
        items = prop.get("items")
        if prop.get("type") == "array" and isinstance(items, dict) and items.get("type") not in flat and items:
            return True
    return False


_ONCE_PER_PLACEHOLDER = re.compile(r"\{([A-Za-z_][A-Za-z0-9_]{0,39})\}")


def check_once_per(tool: str, template: Any, parameters: dict[str, Any]) -> None:
    """Check a `once_per` template the way the API does, so a mistake fails here with a clear message
    instead of as a refused wake. `parameters` is the tool's JSON schema. Raises ValueError."""
    who = f'tool "{tool}": '
    if not isinstance(template, str):
        raise ValueError(f'{who}once_per must be a string, such as "refund:{{order_id}}"')
    if not 3 <= len(template) <= 120:
        raise ValueError(f"{who}once_per must be 3 to 120 characters")
    if not re.fullmatch(r"[A-Za-z0-9_:.\-{}]+", template):
        raise ValueError(f"{who}once_per: letters, digits and _ : . - plus {{argument}} placeholders")
    names = _ONCE_PER_PLACEHOLDER.findall(template)
    if not names:
        raise ValueError(f'{who}once_per needs at least one {{argument}}, such as "refund:{{order_id}}"')
    if re.search(r"[{}]", _ONCE_PER_PLACEHOLDER.sub("", template)):
        raise ValueError(f"{who}once_per has an unmatched brace")
    props = (parameters or {}).get("properties") or {}
    required = (parameters or {}).get("required")
    for n in names:
        prop = props.get(n)
        if not isinstance(prop, dict) or prop.get("type") == "array":
            raise ValueError(f"{who}once_per {{{n}}} must be a string, number, integer or boolean property of this tool")
        if not isinstance(required, (list, tuple)) or n not in required:
            raise ValueError(f"{who}once_per {{{n}}} must be a required property, so every call has a key")


def _declare(t: "Tool") -> dict[str, Any]:
    """What Argentic is told about a tool: its name, description and schema, and its `once_per` key when it has one."""
    schema = to_argentic_schema(t.parameters)
    decl: dict[str, Any] = {"name": t.name, "description": t.description or t.name, "parameters": schema}
    if t.once_per is not None:
        check_once_per(t.name, t.once_per, schema)
        decl["once_per"] = t.once_per
    return decl


def with_once_per(tools: list["Tool"], once_per: Mapping[str, str] | None) -> list["Tool"]:
    """Set `once_per` on tools by name, for the framework adapters, whose tools have nowhere to carry it:
    `{"refund_order": "refund:{order_id}"}`. Raises ValueError on a name that is not a tool or a template the API would refuse."""
    if not once_per:
        return tools
    names = {t.name for t in tools}
    for k in once_per:
        if k not in names:
            raise ValueError(f'once_per names "{k}", which is not one of the tools')
    out = []
    for t in tools:
        if t.name in once_per:
            check_once_per(t.name, once_per[t.name], to_argentic_schema(t.parameters))
            t = replace(t, once_per=once_per[t.name])
        out.append(t)
    return out


def to_argentic_schema(schema: dict[str, Any]) -> dict[str, Any]:
    """Trim a JSON schema to the subset Argentic accepts: an object of string, number,
    integer, boolean or array-of-those properties, with description, enum and required.
    Framework extras ($schema, additionalProperties, title, defaults) are dropped.

    A nested argument (an object, or an array of objects) cannot be trimmed without losing what is
    inside it. The API reads such a schema as a JSON Schema for the arguments, so it goes through
    as it is, less the `$schema` marker."""
    if _is_nested(schema):
        return {k: v for k, v in schema.items() if k != "$schema"}
    props: dict[str, Any] = {}
    for name, prop in (schema or {}).get("properties", {}).items():
        out = {k: prop[k] for k in ("type", "description", "enum") if k in prop}
        if prop.get("type") == "array" and isinstance(prop.get("items"), dict) and "type" in prop["items"]:
            out["items"] = {"type": prop["items"]["type"]}
        props[name] = out
    result: dict[str, Any] = {"type": "object", "properties": props}
    if schema and schema.get("required"):
        result["required"] = list(schema["required"])
    return result


def run(
    client: Argentic,
    *,
    agent: str,
    run_id: str,
    task: str | None = None,
    tools: list[Tool],
    ledger_path: str | None = None,
    fire_due: bool = False,
    schedule: bool = False,
    model: Mapping[str, Any],
    system: str | None = None,
    max_steps: int = 8,
    limits: Mapping[str, Any] | None = None,
    on_wake_start: Callable[[int], None] | None = None,
    on_wake: Callable[[int, str, str, bool], None] | None = None,
    on_action: Callable[[int, str, Any, bool], None] | None = None,
    crash_after_actions: int | None = None,
    crash: Callable[[], None] = _kill_self,
    log: Callable[[str], None] = print,
    structured_results: bool = True,
) -> RunResult:
    """Run a task to the end. Start it again after a crash and it resumes
    without repeating a finished action. Actions cut off mid-run run again,
    so handlers should use ctx.idempotency_key (at-least-once).

    `task` is the new event: what happened since the agent last ran, never the earlier messages. Pass `fire_due=True`
    instead (no task) to wake the agent for the plans whose time has come; it costs nothing when none is due.
    `schedule=True` says your app will wake the agent at the `wake_at` this run returns (`RunResult.wake_at`), so the
    agent may put a time on a plan; send it on every run of that agent. `ledger_path` is where finished actions are
    kept across a restart; leave it out and they are kept in memory for this call only, so make handlers safe to repeat.

    `model` is required: name yours (`{"provider": ...}` or `{"base_url": ...}`, and `id`; `prices` only if a spend limit applies); there is no default. Hooks: `on_wake_start(step)` just before each wake is sent (the first answer can
    take several seconds), `on_wake(step, wake_id, status, replayed)` after each answer, where `replayed` means the
    API sent back its stored answer or the ledger kept a stopped one, and `on_action(seq, tool, result, fresh)` for
    every action, `fresh` being False for one the ledger says already finished, which is not run again.

    Each follow-up wake carries the tool results as the structured `results` field, so the API journals the real result
    of every call and the agent reads each as that call's result; with `structured_results=False` they go as message
    text instead (a server that does not know the field is detected once and sent the text from then on)."""
    if fire_due == (task is not None):
        raise ValueError("run: pass `task` (the new event) or `fire_due=True`, not both and not neither")
    ledger = Ledger(ledger_path)
    by_name = {t.name: t for t in tools}
    declared = [_declare(t) for t in tools]
    wakes: list[str] = []
    spent = 0.0
    reply, status, steps = "", "max_steps", 0
    wake_at: str | None = None
    previous: list[dict[str, Any]] = []  # [{tool, seq, result}] from the ledger
    fresh = 0  # actions newly executed in this process

    for step in range(max_steps):
        answers = structured_results and step > 0 and bool(previous)
        if step == 0:
            message = task
        elif answers:
            message = None  # the results go as `results`, and the agent reads each as its call's result
        else:
            message = "Results of the tools you asked for:\n" + json.dumps(previous)
        key = _key_part(f"{run_id}.{step}")[:128]
        if on_wake_start:
            on_wake_start(step)
        # A stopped wake kept in the ledger is not asked again: its actions get their results under the next key.
        kept = ledger.get_wake(key)
        if kept is not None:
            resp = WakeResponse(**{**kept, "replayed": True})
        else:
            resp = client.wake(
                agent, None if (fire_due and step == 0) else message, model=model, idempotency_key=key,
                system=system, tools=declared, limits=limits, fire_due=fire_due and step == 0, schedule=schedule,
                results=[{"seq": p["seq"], "result": p["result"]} for p in previous] if structured_results and step > 0 and previous else None,
            )
            if resp.status in _CARRIES_ON and resp.actions:
                ledger.put_wake(key, {k: v for k, v in vars(resp).items() if k != "replayed"})
        steps = step + 1
        if resp.wake_id:  # a fire_due wake with nothing due has none
            wakes.append(resp.wake_id)
        spent += resp.spent_usd
        reply, status = resp.reply, resp.status
        wake_at = resp.wake_at
        note = " (stopped answer kept in the ledger)" if kept is not None else " (answer replayed)" if resp.replayed else ""
        log(f"step {step}: wake {resp.wake_id or '(nothing due)'} status={resp.status}{note}")
        if on_wake:
            on_wake(step, resp.wake_id, resp.status, resp.replayed)

        previous = []
        for action in resp.actions:
            seq, name = int(action["seq"]), action["tool"]
            lkey = f"{agent}:{seq}"
            entry = ledger.get(lkey)
            if entry is not None:
                log(f"  skip seq {seq} {name}: already done before")
                if on_action:
                    on_action(seq, name, entry["result"], False)
            else:
                tool = by_name.get(name)
                args = action.get("args") or {}
                if tool is None:
                    result: Any = {"error": "unknown tool"}
                else:
                    try:
                        result = _settle(tool.execute(args, ToolContext(seq, lkey)))
                    except RetryLater:
                        raise
                    except Exception as e:  # recorded, the agent hears about it
                        result = {"error": str(e)}
                result = json.loads(json.dumps(result, default=str))
                entry = {"tool": name, "args": args, "result": result,
                         "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
                ledger.put(lkey, entry)  # written before the next action
                log(f"  ran seq {seq} {name}")
                if on_action:
                    on_action(seq, name, result, True)
                fresh += 1
                if crash_after_actions and fresh >= crash_after_actions:
                    log(f"  simulated crash after {fresh} new action(s)")
                    crash()
            previous.append({"tool": name, "seq": seq, "result": entry["result"]})

        if not resp.actions or not (resp.status == "done" or resp.status in _CARRIES_ON):
            break

    return RunResult(reply=reply, wakes=wakes, steps=steps, status=status, spent_usd=spent, wake_at=wake_at)


def run_durable(*args: Any, **kwargs: Any) -> RunResult:
    """Deprecated: renamed to `run` in 0.2.0. Same function; this name stays so existing code keeps working."""
    warnings.warn("run_durable is renamed to run", DeprecationWarning, stacklevel=2)
    return run(*args, **kwargs)
