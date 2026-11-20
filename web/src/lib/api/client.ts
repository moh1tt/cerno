// SPDX-License-Identifier: AGPL-3.0-or-later
// Typed API client generated from the FastAPI OpenAPI schema.
// Never hand-write fetch types: change the Python API, then run `pnpm gen:api`.
import createClient from "openapi-fetch";

import type { components, paths } from "./schema.gen";

export const api = createClient<paths>({
  // Same origin as the SPA (the server serves both).
  baseUrl: globalThis.location?.origin ?? "",
  // Resolve fetch per call rather than at import, so tests and polyfills can replace it.
  fetch: (request: Request) => globalThis.fetch(request),
});

export type Schemas = components["schemas"];
export type Health = Schemas["Health"];
