import "@testing-library/jest-dom/vitest";
import { cleanup } from "@testing-library/react";
import { afterAll, afterEach, beforeAll } from "vitest";
import { server } from "./server";

// ---------------------------------------------------------------------------------------
// Test-environment shims (jsdom DOM classes + Node's undici fetch). Application code is
// unaffected: real browsers do not have these mismatches.
// ---------------------------------------------------------------------------------------

// 1. jsdom's AbortSignal is rejected by undici's `Request` ("Expected signal to be an
//    instance of AbortSignal"). React Router's data router creates such Requests on
//    navigation: retry without the foreign signal in exactly that case.
const NativeRequest = globalThis.Request;
class JsdomCompatibleRequest extends NativeRequest {
  constructor(input: RequestInfo | URL, init?: RequestInit) {
    try {
      super(input, init);
    } catch (error) {
      if (!(error instanceof TypeError) || !init?.signal) throw error;
      const rest = { ...init };
      delete rest.signal;
      super(input, rest);
    }
  }
}
globalThis.Request = JsdomCompatibleRequest as typeof Request;

// 2. undici cannot serialise jsdom's FormData (it sends "[object FormData]"), and under
//    jsdom it also drops File contents. Browsers send real multipart, so encode the same
//    wire format here (RFC 7578) before fetching — tests then inspect genuine multipart.
function readBytes(blob: Blob): Promise<Uint8Array> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(new Uint8Array(reader.result as ArrayBuffer));
    reader.onerror = () => reject(reader.error);
    reader.readAsArrayBuffer(blob);
  });
}

async function encodeMultipart(form: FormData): Promise<{ body: Buffer; contentType: string }> {
  const boundary = `----eps-test-${Math.random().toString(16).slice(2)}`;
  const chunks: Buffer[] = [];
  for (const [name, value] of form.entries()) {
    if (typeof value === "string") {
      chunks.push(Buffer.from(
        `--${boundary}\r\nContent-Disposition: form-data; name="${name}"\r\n\r\n${value}\r\n`));
    } else {
      chunks.push(Buffer.from(
        `--${boundary}\r\nContent-Disposition: form-data; name="${name}"; filename="${value.name}"\r\n` +
          `Content-Type: ${value.type || "application/octet-stream"}\r\n\r\n`));
      chunks.push(Buffer.from(await readBytes(value)));
      chunks.push(Buffer.from("\r\n"));
    }
  }
  chunks.push(Buffer.from(`--${boundary}--\r\n`));
  return { body: Buffer.concat(chunks), contentType: `multipart/form-data; boundary=${boundary}` };
}

/** Installed AFTER server.listen() so it wraps MSW's fetch interceptor. */
function installMultipartFetch() {
  const inner = globalThis.fetch;
  globalThis.fetch = (async (input: RequestInfo | URL, init?: RequestInit) => {
    if (init?.body instanceof FormData) {
      const { body, contentType } = await encodeMultipart(init.body);
      const headers = new Headers(init.headers);
      headers.set("Content-Type", contentType);
      return inner(input, { ...init, headers, body });
    }
    return inner(input, init);
  }) as typeof fetch;
}

beforeAll(() => {
  server.listen({ onUnhandledRequest: "error" });
  installMultipartFetch();
});
afterEach(() => {
  cleanup(); // unmount first so no in-flight polling outlives this test's handlers
  server.resetHandlers();
  document.cookie.split(";").forEach((c) => {
    const name = c.split("=")[0]?.trim();
    if (name) document.cookie = `${name}=; expires=Thu, 01 Jan 1970 00:00:00 GMT; path=/`;
  });
});
afterAll(() => server.close());
