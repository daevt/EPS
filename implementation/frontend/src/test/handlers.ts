import { http, HttpResponse } from "msw";

// Base handlers shared by all tests; individual tests add their own with server.use().
export const handlers = [
  http.get("*/api/v1/health", () => HttpResponse.json({ status: "ok" })),
];
