"""Template for adding any other model provider (OpenRouter, a university gateway, a local model).

Steps
1. Copy this file to `<vendor>_provider.py` and rename the class.
2. Fill in `complete`: send `request.system` and `request.user`, ask for JSON that matches
   `request.schema`, and return a `Response` with the parsed JSON and the token usage.
3. Add one entry under "providers" in `config/settings.json`:
       "myvendor": {"class": "commonthread.providers.myvendor_provider:MyVendorProvider",
                    "api_key_env": "MYVENDOR_API_KEY"}
4. Point a task at it under "routing", for example:
       "coding": {"provider": "myvendor", "model": "<model id>", "effort": "medium", "batch": false}
5. Add its prices to `config/cost_model.json` so the budget guard can price its calls.

No stage needs to change. The budget guard, saved answers, verification and review work the same
for every provider, because they only see `Request` and `Response`.
"""
from __future__ import annotations

import os

from .base import Provider, Request, Response, Usage


class TemplateProvider(Provider):
    name = "template"
    paid = True

    def __init__(self, api_key_env: str = "MYVENDOR_API_KEY", **options):
        super().__init__(**options)
        self.api_key_env = api_key_env

    def complete(self, request: Request) -> Response:
        api_key = os.environ.get(self.api_key_env)
        if not api_key:
            raise RuntimeError(f"Set the {self.api_key_env} environment variable.")
        # 1. Call the vendor with request.system, request.user and request.schema.
        # 2. Parse the JSON answer into `data`.
        # 3. Read token counts from the vendor's usage fields.
        raise NotImplementedError("Fill in the vendor call. See the steps at the top of this file.")
        # return Response(data=data, usage=Usage(input_tokens=..., output_tokens=...), model=request.model)
