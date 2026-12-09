"""The one interface every model provider implements.

A stage never imports a vendor SDK. It builds a `Request` for a named task and hands it to
whichever provider `config/settings.json` routes that task to. Adding a provider is therefore
one new file and one settings entry (see `template_provider.py`).
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field


@dataclass
class Request:
    task: str                     # coding | document_facts | meaning_check | concept_induction | ask
    system: str                   # instructions + codebook: identical on every call, so cacheable
    user: str                     # the page or document text for this call
    schema: dict                  # JSON schema the answer must match
    model: str = "mock-coder"
    effort: str = "medium"
    meta: dict = field(default_factory=dict)   # doc type, page number... never sent to a vendor as-is
    max_tokens: int = 16000                    # output allowance; the budget guard prices its worst case
    images: list = field(default_factory=list)  # PNG bytes, sent before the text (page reading)
    salt: str = ""                             # set for a repeat run: the same request then counts as a new one. Never sent to a vendor

    def fingerprint(self) -> str:
        """Key for saved answers: any change to model, prompt, schema or text changes the key."""
        pictures = [hashlib.sha256(i).hexdigest() for i in self.images]
        blob = json.dumps([self.task, self.model, self.effort, self.system, self.user, self.schema, pictures] + ([self.salt] if self.salt else []), sort_keys=True)
        return hashlib.sha256(blob.encode("utf-8")).hexdigest()[:24]


@dataclass
class Usage:
    input_tokens: int = 0         # fresh input, billed at the full input price
    cache_read_tokens: int = 0    # cached prefix re-read at the cache price
    cache_write_tokens: int = 0
    output_tokens: int = 0

    def add(self, other: "Usage") -> None:
        self.input_tokens += other.input_tokens
        self.cache_read_tokens += other.cache_read_tokens
        self.cache_write_tokens += other.cache_write_tokens
        self.output_tokens += other.output_tokens


@dataclass
class Response:
    data: dict                    # parsed JSON matching Request.schema
    usage: Usage
    model: str
    stop_reason: str = "end_turn"
    from_saved: bool = False
    deferred: bool = False        # held back for a batch: the data is empty for now


class Provider:
    """Subclass and implement `complete`. `paid` tells the budget guard whether calls cost money."""

    name = "base"
    paid = True

    def __init__(self, **options):
        self.options = options

    def complete(self, request: Request) -> Response:  # pragma: no cover - interface
        raise NotImplementedError

    def count_tokens(self, text: str, model: str) -> int:
        """Rough count used for estimates when no vendor tokenizer is available."""
        return estimate_tokens(text)

    # -- batches: a provider without a batch service answers the requests one by one when the batch is collected
    _batches: dict = {}

    def submit_batch(self, requests: list[Request]) -> str:
        batch_id = f"local-{len(Provider._batches) + 1}-{requests[0].fingerprint()[:8]}"
        Provider._batches[batch_id] = list(requests)
        return batch_id

    def batch_done(self, batch_id: str) -> bool:
        return True

    def batch_results(self, batch_id: str) -> dict[str, Response]:
        return {r.fingerprint(): self.complete(r) for r in Provider._batches.pop(batch_id, [])}


def estimate_tokens(text: str, tokens_per_word: float = 1.75) -> int:
    """Estimate only. Current Claude models produce about 30% more tokens than older ones for the
    same text; 1.75 tokens per English word reflects that. Replace with the vendor's free
    token-counting call before trusting a budget to the dollar."""
    return int(len(text.split()) * tokens_per_word)
