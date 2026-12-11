"""Control: the model gateway, the budget guard, saved answers and the cost ledger.

Every model call in the pipeline goes through `Gateway.call`. That one choke point is what makes
the budget enforceable and the provider swappable.

Paid runs add two things, both under `settings["budget"]`:
  cap_usd     a hard cap for the run. Before every paid call the guard adds the worst case for
              that call (all input at full price, the whole output allowance used) to what has
              been spent, and refuses the call if the sum would pass the cap.
  state_dir   a folder where answers and the running total are saved. A second run reads the
              total back, so the cap holds across runs, and an answer already paid for is reused.
  price_as    {task: model}. A call to the free stand-in is priced as if that model had answered, so a
              mock run shows what the live run would cost. Nothing is spent. The cap applies to it too.

Batch runs. A task whose route says `batch` is not sent when the gateway is told to hold: the request is kept in
`held`, the caller gets an empty answer marked `deferred`, and the run goes on. The held requests are then sent
as one batch at half price. When the batch comes back its answers are stored like any other saved answer, so the
next pass of the same run finds them and pays nothing more.

Repeat runs. `salt` makes the same request count as a new one for the tasks named in `salt_tasks`, so the same
page can be classified several times to see whether the answer holds.
"""
from __future__ import annotations

import json
from collections import defaultdict
from pathlib import Path

from .cost import price_usage
from .providers import Request, Response, Usage, estimate_tokens, load_provider


class BudgetError(RuntimeError):
    """Raised instead of making a call that settings do not allow."""


class Gateway:
    def __init__(self, settings: dict, cost_model: dict, spent_this_month: float = 0.0):
        self.settings = settings
        self.cost_model = cost_model
        self.saved: dict[str, Response] = {}
        self.spent = spent_this_month
        self.ledger = defaultdict(lambda: {"calls": 0, "saved_hits": 0, "usage": Usage(), "usd": 0.0})
        self.on_spend = None           # called with the dollars of each paid call, for a live total
        self.hold = False              # True: calls whose route says batch are collected, not sent
        self.held: dict[str, Request] = {}
        self.salt, self.salt_tasks = "", ("coding",)
        state = settings.get("budget", {}).get("state_dir")
        self.state_dir = Path(state) if state else None
        if self.state_dir:
            (self.state_dir / "answers").mkdir(parents=True, exist_ok=True)
            total = self.state_dir / "spend.json"
            if total.exists():
                self.spent = json.loads(total.read_text(encoding="utf-8"))["usd"]

    # -- saved answers on disk (paid runs only) --------------------------------------------
    def _load_saved(self, key: str) -> Response | None:
        if key in self.saved:
            return self.saved[key]
        path = self.state_dir / "answers" / f"{key}.json" if self.state_dir else None
        if path and path.exists():
            d = json.loads(path.read_text(encoding="utf-8"))
            self.saved[key] = Response(data=d["data"], usage=Usage(**d["usage"]), model=d["model"], stop_reason=d["stop_reason"])
            return self.saved[key]
        return None

    def _store(self, key: str, response: Response, usd: float, task: str) -> None:
        if response.stop_reason == "max_tokens" or not response.data:      # cut off or unreadable: paid for, never reused
            if self.state_dir:
                (self.state_dir / "spend.json").write_text(json.dumps({"usd": round(self.spent, 6)}), encoding="utf-8")
            return
        self.saved[key] = response
        if not self.state_dir:
            return
        (self.state_dir / "answers" / f"{key}.json").write_text(json.dumps({
            "task": task, "model": response.model, "stop_reason": response.stop_reason, "usd": round(usd, 6),
            "usage": vars(response.usage), "data": response.data}, ensure_ascii=False), encoding="utf-8")
        (self.state_dir / "spend.json").write_text(json.dumps({"usd": round(self.spent, 6)}), encoding="utf-8")

    def worst_case(self, request: Request, model: str | None = None) -> float:
        """Dollars if every input token is billed fresh and the whole output allowance is used."""
        p = self.cost_model["models"].get(model or request.model)
        if not p:
            return 0.0
        tokens_in = estimate_tokens(request.system + " " + request.user) * 1.3 + 500      # margin for the schema and a low estimate
        tokens_in += 4000 * len(request.images)                                            # a page image is at most about this many tokens
        return (tokens_in * p["input"] * 1.25 + request.max_tokens * p["output"]) / 1_000_000

    def call(self, task: str, system: str, user: str, schema: dict, meta: dict | None = None,
             images: list | None = None) -> Response:
        route = self.settings["routing"][task]
        provider = load_provider(route["provider"], self.settings)
        request = Request(task=task, system=system, user=user, schema=schema,
                          model=route["model"], effort=route.get("effort", "medium"), meta=meta or {},
                          max_tokens=route.get("max_tokens", 16000), images=images or [],
                          salt=self.salt if task in self.salt_tasks else "")
        entry = self.ledger[(task, route["model"])]

        key = request.fingerprint()
        saved = self._load_saved(key)
        if saved is not None:                       # saved answer: an unchanged request is never paid for twice
            entry["saved_hits"] += 1
            return Response(data=saved.data, usage=Usage(), model=saved.model, stop_reason=saved.stop_reason, from_saved=True)

        if self.hold and route.get("batch"):       # goes in the batch: nothing is sent now
            self.held[key] = request
            return Response(data={}, usage=Usage(), model=route["model"], stop_reason="deferred", deferred=True)

        shadow = None if provider.paid else (self.settings.get("budget", {}).get("price_as") or {}).get(task)
        if shadow:
            cap = self.settings["budget"].get("cap_usd")
            if cap is not None and self.spent + self.worst_case(request, shadow) > cap:
                raise BudgetError(f"Cap of ${cap:.2f} would be passed: ${self.spent:.4f} counted so far, and this call could cost "
                                  f"up to ${self.worst_case(request, shadow):.4f}. Nothing was sent.")
        if provider.paid:
            budget = self.settings["budget"]
            if not budget["allow_paid_calls"]:
                raise BudgetError(
                    f"Task {task!r} is routed to paid provider {route['provider']!r}, but budget.allow_paid_calls "
                    "is false in settings. Nothing was sent.")
            if budget["hard_stop"] and self.spent >= budget["monthly_usd"]:
                raise BudgetError(f"Monthly budget of ${budget['monthly_usd']} is used up. Nothing was sent.")
            cap = budget.get("cap_usd")
            if cap is not None and self.spent + self.worst_case(request) > cap:
                raise BudgetError(f"Cap of ${cap:.2f} would be passed: ${self.spent:.4f} spent, and this call could cost "
                                  f"up to ${self.worst_case(request):.4f}. Nothing was sent.")

        response = provider.complete(request)
        usd = price_usage(response.usage, shadow or response.model, self.cost_model, batch=route.get("batch", False))
        self.spent += usd
        if usd and self.on_spend:
            self.on_spend(usd, task)
        entry["calls"] += 1
        entry["usage"].add(response.usage)
        entry["usd"] += usd
        if provider.paid or shadow:
            self._store(key, response, usd, task)
        else:
            self.saved[key] = response
        return response

    # -- batches ----------------------------------------------------------------------------
    def submit_held(self) -> dict | None:
        """Send every held request as one batch. Returns what is needed to collect it later, or None if nothing is held."""
        if not self.held:
            return None
        requests = list(self.held.values())
        provider = load_provider(self.settings["routing"][requests[0].task]["provider"], self.settings)
        budget = self.settings.get("budget", {})
        shadow = None if provider.paid else (budget.get("price_as") or {})
        cap = budget.get("cap_usd")
        worst = sum(self.worst_case(r, (shadow or {}).get(r.task)) for r in requests) * self.cost_model["batch_discount"]
        if cap is not None and (provider.paid or shadow) and self.spent + worst > cap:
            raise BudgetError(f"Cap of ${cap:.2f} would be passed: ${self.spent:.4f} spent, and this batch could cost up to ${worst:.4f}. Nothing was sent.")
        batch_id = provider.submit_batch(requests)
        out = {"id": batch_id, "provider": self.settings["routing"][requests[0].task]["provider"],
               "requests": {key: r.task for key, r in self.held.items()}}
        self.held = {}
        return out

    def batch_done(self, batch: dict) -> bool:
        return load_provider(batch["provider"], self.settings).batch_done(batch["id"])

    def collect(self, batch: dict) -> dict:
        """Store the answers of a finished batch as saved answers, at the batch price. Returns counts and dollars."""
        provider = load_provider(batch["provider"], self.settings)
        shadow = None if provider.paid else (self.settings.get("budget", {}).get("price_as") or {})
        results, usd_all = provider.batch_results(batch["id"]), 0.0
        for key, response in results.items():
            task = batch["requests"].get(key)
            if task is None or not response.data:
                continue
            usd = price_usage(response.usage, (shadow or {}).get(task) or response.model, self.cost_model, batch=True)
            self.spent += usd
            usd_all += usd
            if usd and self.on_spend:
                self.on_spend(usd, task)
            entry = self.ledger[(task, self.settings["routing"][task]["model"])]
            entry["calls"] += 1
            entry["usage"].add(response.usage)
            entry["usd"] += usd
            self._store(key, response, usd, task)
        return {"answered": sum(1 for k, r in results.items() if k in batch["requests"] and r.data), "asked": len(batch["requests"]), "usd": round(usd_all, 6)}

    def summary(self) -> list[dict]:
        return [{"task": task, "model": model, "calls": e["calls"], "saved_hits": e["saved_hits"],
                 "input_tokens": e["usage"].input_tokens, "cached_tokens": e["usage"].cache_read_tokens,
                 "output_tokens": e["usage"].output_tokens, "usd": round(e["usd"], 4)}
                for (task, model), e in self.ledger.items()]
