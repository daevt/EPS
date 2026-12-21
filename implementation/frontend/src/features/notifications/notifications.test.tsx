/** T145 — notifications: unread count, mark read updates it, 30 s polling interval. */
import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import { describe, expect, it } from "vitest";
import type { Notification } from "../../api/types";
import { makeMe } from "../../test/fixtures";
import { API, renderApp } from "../../test/render";
import { server } from "../../test/server";
import { NOTIFICATION_POLL_MS } from "./NotificationBell";

function note(id: string, read = false): Notification {
  return { id, type: "ESCROW_STATE_CHANGED", message: `Message ${id}`, escrow_id: null,
    created_at: "2026-11-25T09:00:00Z", read_at: read ? "2026-11-25T09:05:00Z" : null };
}

describe("notifications", () => {
  it("shows the unread count and updates it after mark as read", async () => {
    let notes = [note("a"), note("b"), note("c", true)];
    const { router } = renderApp("/app/notifications", { me: makeMe() });
    server.use(
      http.get(`${API}/notifications`, () => HttpResponse.json(notes)),
      http.post(`${API}/notifications/a/read`, () => {
        notes = notes.map((n) => (n.id === "a" ? note("a", true) : n));
        return new HttpResponse(null, { status: 204 });
      }),
    );
    await router.navigate("/app/notifications");
    const bell = await screen.findByRole("link", { name: "Notifications, 2 unread" });
    expect(within(bell).getByTestId("unread-count")).toHaveTextContent("2");
    const item = (await screen.findByText("Message a")).closest("li")!;
    await userEvent.click(within(item).getByRole("button", { name: "Mark as read" }));
    expect(await screen.findByRole("link", { name: "Notifications, 1 unread" })).toBeInTheDocument();
  });

  it("polls every 30 seconds", () => {
    expect(NOTIFICATION_POLL_MS).toBe(30_000);
  });

  it("empty state", async () => {
    renderApp("/app/notifications", { me: makeMe() });
    expect(await screen.findByText("You have no notifications.")).toBeInTheDocument();
  });
});
