import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, renderHook, waitFor } from "@testing-library/react";
import { http, HttpResponse } from "msw";
import { createElement, type ReactNode } from "react";
import { server } from "../test/server";
import { ApiError, apiFetch, readCookie, useIdempotentMutation } from "./client";

function wrapper({ children }: { children: ReactNode }) {
  const qc = new QueryClient({ defaultOptions: { mutations: { retry: false } } });
  return createElement(QueryClientProvider, { client: qc }, children);
}

describe("apiFetch", () => {
  it("sends CSRF token and Idempotency-Key on mutating requests", async () => {
    document.cookie = "eps_csrf=csrf-abc; path=/";
    let seen: Headers | undefined;
    server.use(
      http.post("*/api/v1/escrows", ({ request }) => {
        seen = request.headers;
        return HttpResponse.json({ id: "e1" }, { status: 201 });
      }),
    );
    const result = await apiFetch<{ id: string }>("/escrows", {
      method: "POST",
      body: { amount_vnd: 1000 },
      idempotencyKey: "key-123456",
    });
    expect(result.id).toBe("e1");
    expect(seen?.get("X-CSRF-Token")).toBe("csrf-abc");
    expect(seen?.get("Idempotency-Key")).toBe("key-123456");
    expect(seen?.get("Content-Type")).toBe("application/json");
  });

  it("does not send CSRF token on GET", async () => {
    document.cookie = "eps_csrf=csrf-abc; path=/";
    let seen: Headers | undefined;
    server.use(
      http.get("*/api/v1/escrows", ({ request }) => {
        seen = request.headers;
        return HttpResponse.json({ items: [] });
      }),
    );
    await apiFetch("/escrows");
    expect(seen?.get("X-CSRF-Token")).toBeNull();
  });

  it("parses problem+json into ApiError", async () => {
    server.use(
      http.post("*/api/v1/escrows/1/release", () =>
        HttpResponse.json(
          {
            type: "x",
            title: "Conflict",
            status: 409,
            code: "BLOCKED_BY_DISPUTE",
            detail: "Dispute is open",
            correlation_id: "req-9",
          },
          { status: 409, headers: { "Content-Type": "application/problem+json" } },
        ),
      ),
    );
    const err = await apiFetch("/escrows/1/release", { method: "POST" }).catch((e) => e);
    expect(err).toBeInstanceOf(ApiError);
    expect((err as ApiError).problem).toMatchObject({
      status: 409,
      code: "BLOCKED_BY_DISPUTE",
      detail: "Dispute is open",
      correlationId: "req-9",
    });
  });

  it("returns undefined for 204", async () => {
    server.use(http.post("*/api/v1/auth/logout", () => new HttpResponse(null, { status: 204 })));
    await expect(apiFetch("/auth/logout", { method: "POST" })).resolves.toBeUndefined();
  });

  it("maps network failures to NETWORK_ERROR", async () => {
    server.use(http.get("*/api/v1/escrows", () => HttpResponse.error()));
    const err = (await apiFetch("/escrows").catch((e) => e)) as ApiError;
    expect(err.problem.code).toBe("NETWORK_ERROR");
  });

  it("reads cookies by name", () => {
    document.cookie = "other=1; path=/";
    document.cookie = "eps_csrf=a%20b; path=/";
    expect(readCookie("eps_csrf")).toBe("a b");
    expect(readCookie("missing")).toBeUndefined();
  });
});

describe("useIdempotentMutation", () => {
  it("reuses the key when retrying a failed action and uses a new key after success", async () => {
    const keys: string[] = [];
    let calls = 0;
    server.use(
      http.post("*/api/v1/escrows", ({ request }) => {
        keys.push(request.headers.get("Idempotency-Key") ?? "");
        calls += 1;
        return calls === 1
          ? HttpResponse.json({ status: 503, code: "TEMPORARILY_UNAVAILABLE" }, { status: 503 })
          : HttpResponse.json({ id: `e${calls}` }, { status: 201 });
      }),
    );

    const { result } = renderHook(
      () =>
        useIdempotentMutation((vars: { amount: number }, key) =>
          apiFetch<{ id: string }>("/escrows", { method: "POST", body: vars, idempotencyKey: key }),
        ),
      { wrapper },
    );

    await act(async () => {
      await result.current.mutateAsync({ amount: 1 }).catch(() => undefined);
    });
    await act(async () => {
      await result.current.mutateAsync({ amount: 1 }); // retry of the same action
    });
    await act(async () => {
      await result.current.mutateAsync({ amount: 2 }); // a new action
    });

    await waitFor(() => expect(keys).toHaveLength(3));
    expect(keys[0]).toBe(keys[1]);
    expect(keys[2]).not.toBe(keys[1]);
  });
});
