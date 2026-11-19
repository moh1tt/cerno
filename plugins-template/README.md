# Writing a Cerno provider plugin

Licensed under Apache-2.0, so your plugin can use any license.

A provider is a Python class that turns a vendor API into Cerno's normalized models.
The app never calls vendor APIs directly: it asks the capability router, which picks a
provider, enforces rate limits, falls back on errors and caches responses.

## 1. Implement the class

```python
from typing import ClassVar
from pydantic import BaseModel, SecretStr
from cerno.plugin_sdk import (
    Capability,
    CapabilitySpec,
    Health,
    Latency,
    NotFoundError,
    Provider,
    RateLimit,
    Window,
)
from cerno.plugin_sdk.schemas import Bar, BarsRequest


class Config(BaseModel):
    api_key: SecretStr  # read from the env var EXAMPLE_API_KEY


class ExampleProvider(Provider):
    id = "example"
    display_name = "Example Data"
    homepage = "https://example.com"
    signup_url = "https://example.com/signup"
    terms_url = "https://example.com/terms"
    config_schema = Config
    rate_limits = (RateLimit(60, Window.MINUTE), RateLimit(500, Window.DAY))
    capabilities: ClassVar = {Capability.BARS_DAILY: CapabilitySpec(latency=Latency.EOD)}

    async def healthcheck(self) -> Health:
        r = await self.ctx.http.get("https://api.example.com/status", headers=self._auth())
        return Health(ok=r.status_code == 200)

    async def bars_daily(
        self, req: BarsRequest
    ) -> list[Bar]: ...  # call the API with self.ctx.http, return list[Bar]
```

Rules:

- One `async` method per declared capability, named after it (`bars.daily` → `bars_daily`).
- Return only models from `cerno.plugin_sdk.schemas`; timestamps must be timezone-aware.
- Use the shared `self.ctx.http` client (don't create your own).
- Raise `NotFoundError` (no data), `RateLimitedError` (429), `AuthError` (bad key/plan) or
  `ProviderError` (anything else). The router uses these to decide what to do next.
- Declare every rate limit of the free tier. Secrets in the config must be `SecretStr`.

## 2. Register it

```toml
[project.entry-points."cerno.providers"]
example = "cerno_provider_example:ExampleProvider"
```

## 3. Pass the contract kit

```python
from cerno.plugin_sdk.testing import ProviderContract


class TestExampleContract(ProviderContract):
    provider_cls = ExampleProvider
    config = Config(api_key=SecretStr("test"))
    samples = {Capability.BARS_DAILY: BarsRequest(symbol="AAPL", start=..., end=...)}
    cassette_dir = Path(__file__).parent / "cassettes"
```

Record fixtures once with a real key, then CI replays them offline:

```bash
pip install "cerno-terminal[testing]"
CERNO_RECORD=1 EXAMPLE_API_KEY=... pytest
```

Keys in common headers and query parameters are scrubbed from cassettes, but always review
the YAML before committing.
