/** Mount the real routes in a memory router with a fresh QueryClient and a mocked /auth/me. */
import { QueryClientProvider } from "@tanstack/react-query";
import { render } from "@testing-library/react";
import { http, HttpResponse } from "msw";
import { RouterProvider, createMemoryRouter } from "react-router-dom";
import { createQueryClient, keys } from "../api/queryClient";
import type { Me } from "../api/types";
import { routes } from "../router";
import { problem } from "./fixtures";
import { server } from "./server";

export const API = "*/api/v1";

export function renderApp(path: string, { me = null as Me | null } = {}) {
  document.cookie = "eps_csrf=test-csrf-token; path=/";
  server.use(
    http.get(`${API}/auth/me`, () =>
      me ? HttpResponse.json(me) : HttpResponse.json(problem(401, "UNAUTHENTICATED"), { status: 401 })),
    // Background polling used by the workspace layout; tests override when relevant.
    http.get(`${API}/notifications`, () => HttpResponse.json([])),
  );
  const router = createMemoryRouter(routes, { initialEntries: [path] });
  const queryClient = createQueryClient(() => {
    queryClient.removeQueries({ predicate: (q) => q.queryKey[0] !== "me" });
    queryClient.setQueryData(keys.me, null);
  });
  queryClient.setDefaultOptions({ queries: { retry: false, refetchOnWindowFocus: false } });
  const utils = render(
    <QueryClientProvider client={queryClient}>
      <RouterProvider router={router} />
    </QueryClientProvider>,
  );
  return { ...utils, router, queryClient };
}

/** Record request details (method, headers, body) for assertions. */
export interface Captured {
  method: string;
  url: string;
  headers: Headers;
  body: unknown;
}

export async function capture(request: Request): Promise<Captured> {
  const type = request.headers.get("content-type") ?? "";
  let body: unknown = null;
  if (type.includes("application/json")) body = await request.clone().json();
  else if (type.includes("multipart/form-data")) body = parseMultipart(await request.clone().text(), type);
  return { method: request.method, url: request.url, headers: request.headers, body };
}

export interface Multipart {
  fields: Record<string, string>;
  files: { field: string; filename: string; type: string; content: string }[];
}

/** Minimal multipart/form-data reader for assertions (undici's parser cannot run under
 * jsdom because jsdom replaces the global File class). */
export function parseMultipart(text: string, contentType: string): Multipart {
  const boundary = /boundary=(.+)$/.exec(contentType)?.[1] ?? "";
  const out: Multipart = { fields: {}, files: [] };
  for (const part of text.split(`--${boundary}`)) {
    const [head, ...rest] = part.split("\r\n\r\n");
    const name = /name="([^"]*)"/.exec(head ?? "")?.[1];
    if (!name) continue;
    const content = rest.join("\r\n\r\n").replace(/\r\n$/, "");
    const filename = /filename="([^"]*)"/.exec(head ?? "")?.[1];
    if (filename !== undefined) {
      const mime = /Content-Type: ([^\r\n]+)/i.exec(head ?? "")?.[1] ?? "";
      out.files.push({ field: name, filename, type: mime, content });
    } else {
      out.fields[name] = content;
    }
  }
  return out;
}
