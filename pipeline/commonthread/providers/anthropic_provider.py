"""Claude through the official Anthropic SDK.

First run: 1 December 2026, one hospital, under a $3 cap (see `python -m commonthread live`).
`budget.allow_paid_calls` stays false in settings; the live command switches it on for that run
only. The call shapes follow Anthropic's Python documentation: structured output through
`output_config.format`, adaptive thinking, effort inside `output_config`, cache control on the
system block, Message Batches. The batch methods below have not been run.

Install:  pip install anthropic        Key:  set ANTHROPIC_API_KEY (never put a key in this repo)
"""
from __future__ import annotations

import base64
import json
import os

from .base import Provider, Request, Response, Usage


class AnthropicProvider(Provider):
    name = "anthropic"
    paid = True

    def __init__(self, api_key_env: str = "ANTHROPIC_API_KEY", max_tokens: int = 16000, **options):
        super().__init__(**options)
        self.api_key_env = api_key_env
        self.max_tokens = max_tokens
        self._client = None

    # -- client -----------------------------------------------------------------
    def _get_client(self):
        if self._client is None:
            if not os.environ.get(self.api_key_env):
                raise RuntimeError(f"Set the {self.api_key_env} environment variable before using the Anthropic provider.")
            import anthropic  # imported here so the mock pipeline needs no SDK installed
            self._client = anthropic.Anthropic(api_key=os.environ[self.api_key_env])
        return self._client

    def _params(self, request: Request) -> dict:
        """One request body, used for both the direct call and a batch entry."""
        return {
            "model": request.model,
            "max_tokens": min(self.max_tokens, request.max_tokens),
            # The instructions and codebook are the same on every page, so they are marked
            # cacheable: later calls re-read them at the cache price.
            "system": [{"type": "text", "text": request.system, "cache_control": {"type": "ephemeral"}}],
            "messages": [{"role": "user", "content": self._content(request)}],
            "thinking": {"type": "adaptive"},
            "output_config": {
                "effort": request.effort,
                "format": {"type": "json_schema", "schema": request.schema},
            },
        }

    @staticmethod
    def _content(request: Request):
        """Plain text, or page images followed by the text."""
        if not request.images:
            return request.user
        blocks = [{"type": "image", "source": {"type": "base64", "media_type": "image/png",
                                              "data": base64.standard_b64encode(i).decode("ascii")}} for i in request.images]
        return blocks + [{"type": "text", "text": request.user}]

    # -- one call ---------------------------------------------------------------
    def complete(self, request: Request) -> Response:
        message = self._get_client().messages.create(**self._params(request))
        return self._to_response(message)

    @staticmethod
    def _to_response(message) -> Response:
        if message.stop_reason == "refusal":
            return Response(data={}, usage=Usage(), model=message.model, stop_reason="refusal")
        text = next((block.text for block in message.content if block.type == "text"), "")
        u = message.usage
        usage = Usage(
            input_tokens=u.input_tokens,
            cache_read_tokens=getattr(u, "cache_read_input_tokens", 0) or 0,
            cache_write_tokens=getattr(u, "cache_creation_input_tokens", 0) or 0,
            output_tokens=u.output_tokens,
        )
        try:
            data = json.loads(text)
        except json.JSONDecodeError:              # cut off at max_tokens: paid for, but not usable
            return Response(data={}, usage=usage, model=message.model, stop_reason=message.stop_reason or "invalid_json")
        return Response(data=data, usage=usage, model=message.model, stop_reason=message.stop_reason)

    # -- batch: half price, results within a day ----------------------------------
    def submit_batch(self, requests: list[Request]) -> str:
        from anthropic.types.message_create_params import MessageCreateParamsNonStreaming
        from anthropic.types.messages.batch_create_params import Request as BatchRequest

        batch = self._get_client().messages.batches.create(requests=[
            BatchRequest(custom_id=r.fingerprint(), params=MessageCreateParamsNonStreaming(**self._params(r)))
            for r in requests
        ])
        return batch.id

    def batch_done(self, batch_id: str) -> bool:
        return self._get_client().messages.batches.retrieve(batch_id).processing_status == "ended"

    def batch_results(self, batch_id: str) -> dict[str, Response]:
        """Results keyed by request fingerprint. Results arrive in any order."""
        out: dict[str, Response] = {}
        for item in self._get_client().messages.batches.results(batch_id):
            if item.result.type == "succeeded":
                out[item.custom_id] = self._to_response(item.result.message)
        return out

    # -- exact token count: use this to replace the word-based estimate ------------
    def count_tokens(self, text: str, model: str) -> int:
        return self._get_client().messages.count_tokens(
            model=model, messages=[{"role": "user", "content": text}]
        ).input_tokens
