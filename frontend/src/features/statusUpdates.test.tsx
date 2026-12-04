import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";

import { customerA, makeMe, mockFetch, page, renderApp } from "../test/utils";

const UPDATES = [
  { id: "n1", customer: customerA.id, customer_code: "ACME", kind: "sync_failed", title: "Sync failed for ACME", body: "", link: "/patching", created_at: "2026-12-04T08:00:00Z", read_at: null },
  { id: "n2", customer: customerA.id, customer_code: "ACME", kind: "job_finished", title: "Your report is ready (ACME)", body: "", link: "/reports?tab=downloads", created_at: "2026-12-03T08:00:00Z", read_at: "2026-12-03T09:00:00Z" },
];
const KINDS = [
  { key: "new_issues", label: "New alerts", description: "A dashboard alert appears." },
  { key: "sync_failed", label: "Failed syncs", description: "A sync failed." },
];

function routes(prefs: Record<string, unknown> = {}) {
  window.sessionStorage.setItem("okp.selectedCustomer", customerA.id);
  return mockFetch({
    "GET /api/v1/auth/me/": { body: makeMe() },
    "GET /api/v1/customers/": { body: page([customerA]) },
    "GET /api/v1/alerts/unread-count/": { body: { unread: 1 } },
    "GET /api/v1/alerts/": { body: page(UPDATES) },
    "POST /api/v1/alerts/n1/read/": { body: { ok: true } },
    "POST /api/v1/alerts/read-all/": { body: { marked: 1 } },
    "GET /api/v1/alert-subscriptions/": { body: [] },
    "GET /api/v1/notification-preferences/": { body: { follows: ["sync_failed"], email_digest: false, email_available: true, kinds: KINDS, ...prefs } },
    "PATCH /api/v1/notification-preferences/": { body: { follows: ["sync_failed", "new_issues"], email_digest: false, email_available: true, kinds: KINDS } },
  } as never);
}

describe("status updates (NTF-03)", () => {
  it("the bell shows the unread count and lists the latest updates", async () => {
    routes();
    renderApp("/reports");
    const bell = await screen.findByRole("button", { name: "Status updates, 1 unread" });
    expect(bell).toHaveAttribute("aria-expanded", "false");
    await userEvent.click(bell);
    const panel = await screen.findByRole("region", { name: "Status updates" });
    expect(within(panel).getByText("Sync failed for ACME")).toBeInTheDocument();
    expect(within(panel).getByRole("link", { name: "See all updates" })).toHaveAttribute("href", "/alerts");
  });

  it("opening an update marks it read and goes to its page", async () => {
    const { calls } = routes();
    renderApp("/reports");
    await userEvent.click(await screen.findByRole("button", { name: /Status updates/ }));
    const panel = await screen.findByRole("region", { name: "Status updates" });
    await userEvent.click(within(panel).getByRole("link", { name: /Sync failed for ACME/ }));
    await waitFor(() => expect(calls.some((c) => c.method === "POST" && c.url === "/api/v1/alerts/n1/read/")).toBe(true));
    expect(screen.queryByRole("region", { name: "Status updates" })).not.toBeInTheDocument();
  });

  it("Escape closes the bell panel", async () => {
    routes();
    renderApp("/reports");
    await userEvent.click(await screen.findByRole("button", { name: /Status updates/ }));
    await screen.findByRole("region", { name: "Status updates" });
    await userEvent.keyboard("{Escape}");
    expect(screen.queryByRole("region", { name: "Status updates" })).not.toBeInTheDocument();
  });

  it("follow choices are saved", async () => {
    const { calls } = routes();
    renderApp("/alerts?tab=follow");
    const box = await screen.findByRole("checkbox", { name: /New alerts/ });
    expect(box).not.toBeChecked();
    expect(screen.getByRole("checkbox", { name: /Failed syncs/ })).toBeChecked();
    await userEvent.click(box);
    await waitFor(() => expect(calls.some((c) => c.method === "PATCH")).toBe(true));
    const body = JSON.parse(String(calls.find((c) => c.method === "PATCH")?.init?.body));
    expect(body.follows.sort()).toEqual(["new_issues", "sync_failed"]);
  });

  it("the digest is disabled with a note when email is not set up", async () => {
    routes({ email_available: false });
    renderApp("/alerts?tab=follow");
    const digest = await screen.findByRole("checkbox", { name: /daily email digest/i });
    expect(digest).toBeDisabled();
    expect(screen.getByText(/Email is not set up/)).toBeInTheDocument();
  });

  it("moves focus into the panel, closes when focus leaves, and returns focus after Mark all as read", async () => {
    routes();
    renderApp("/reports");
    const bell = await screen.findByRole("button", { name: /Status updates/ });
    expect(bell).not.toHaveAttribute("aria-controls");
    await userEvent.click(bell);
    const panel = await screen.findByRole("region", { name: "Status updates" });
    expect(bell).toHaveAttribute("aria-controls", panel.id);
    await waitFor(() => expect(panel).toHaveFocus());
    await userEvent.click(within(panel).getByRole("button", { name: "Mark all as read" }));
    await waitFor(() => expect(screen.getByRole("button", { name: /Status updates/ })).toHaveFocus());
    // The panel stays open; tabbing past its last link closes it.
    const again = screen.getByRole("region", { name: "Status updates" });
    within(again).getByRole("link", { name: "What I follow" }).focus();
    await userEvent.tab();
    await waitFor(() => expect(screen.queryByRole("region", { name: "Status updates" })).not.toBeInTheDocument());
  });
});
