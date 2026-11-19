// SPDX-License-Identifier: AGPL-3.0-or-later
// Typed API client generated from the FastAPI OpenAPI schema.
// Never hand-write fetch types: change the Python API, then run `pnpm gen:api`.
import createClient from "openapi-fetch";

import type { components, paths } from "./schema.gen";

export const api = createClient<paths>({ baseUrl: "/" });

export type Schemas = components["schemas"];
export type Health = Schemas["Health"];
