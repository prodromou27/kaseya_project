import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";

import type { Customer, CustomerDeletion } from "../lib/types";
import { customerA, makeMe, mockFetch, page, renderApp } from "../test/utils";

const archived: Customer = { ...customerA, status: "archived" };
const job = (over: Partial<CustomerDeletion>): CustomerDeletion => ({
  id: "d1", state: "queued", step: "", done_models: 0, total_models: 57, error: "", created_at: "2026-12-04T10:00:00Z", finished_at: null, ...over,
});

function routes(customer: Customer, opts: { superAdmin?: boolean; fail?: boolean } = { superAdmin: true }) {
  let polls = 0;
  return mockFetch({
    "GET /api/v1/auth/me/": { body: makeMe(opts.superAdmin ? { is_super_admin: true, global_role: "super_admin" } : {}) },
    "GET /api/v1/customers/": { body: page([customer]) },
    [`GET /api/v1/customers/${customer.id}/`]: { body: customer },
    [`POST /api/v1/customers/${customer.id}/delete/`]: (init?: RequestInit) => {
      const body = JSON.parse(String(init?.body));
      return body.confirm_code === customer.code ? { status: 202, body: job({}) } : { status: 400, body: { error: { code: "validation_error", message: "Invalid input.", details: {}, request_id: "r" } } };
    },
    [`GET /api/v1/customers/${customer.id}/deletion/`]: () => {
      polls += 1;
      if (polls < 2) return { body: job({ state: "running", step: "assets", done_models: 20 }) };
      return { body: opts.fail ? job({ state: "failed", error: "RuntimeError", done_models: 30 }) : job({ state: "done", done_models: 57, finished_at: "2026-12-04T10:01:00Z" }) };
    },
  } as never);
}

async function openDetails() {
  renderApp(`/customers/${customerA.id}`);
  await userEvent.click(await screen.findByRole("tab", { name: "Details" }));
}

describe("permanent customer delete (USR-06)", () => {
  it("is offered only to super admins on archived customers", async () => {
    routes({ ...customerA, status: "active" });
    await openDetails();
    expect(screen.queryByRole("button", { name: "Delete permanently" })).not.toBeInTheDocument();
    expect(screen.getByText(/Archive the customer first/)).toBeInTheDocument();
  });

  it("is hidden from non-super-admins", async () => {
    routes(archived, { superAdmin: false });
    await openDetails();
    expect(screen.queryByRole("button", { name: "Delete permanently" })).not.toBeInTheDocument();
  });

  it("needs the code typed, sends it and shows progress until deleted", async () => {
    const { calls } = routes(archived);
    await openDetails();
    await userEvent.click(screen.getByRole("button", { name: "Delete permanently" }));
    const form = screen.getByRole("form", { name: "Delete ACME permanently" });
    const confirm = within(form).getByRole("button", { name: "Delete customer" });
    expect(confirm).toBeDisabled();
    await userEvent.type(within(form).getByLabelText(/Type the customer code/), "acme");
    expect(confirm).toBeDisabled(); // exact, case-sensitive
    await userEvent.clear(within(form).getByLabelText(/Type the customer code/));
    await userEvent.type(within(form).getByLabelText(/Type the customer code/), "ACME");
    await userEvent.click(confirm);
    await waitFor(() => expect(calls.some((c) => c.method === "POST")).toBe(true));
    expect(JSON.parse(String(calls.find((c) => c.method === "POST")?.init?.body))).toEqual({ confirm_code: "ACME" });
    expect(await screen.findByRole("progressbar", { name: "Deleting ACME" })).toBeInTheDocument();
    expect(await screen.findByText(/ACME was deleted/, undefined, { timeout: 4000 })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Back to customers" })).toHaveAttribute("href", "/customers");
  });

  it("shows a failure", async () => {
    routes(archived, { superAdmin: true, fail: true });
    await openDetails();
    await userEvent.click(screen.getByRole("button", { name: "Delete permanently" }));
    const form = screen.getByRole("form", { name: "Delete ACME permanently" });
    await userEvent.type(within(form).getByLabelText(/Type the customer code/), "ACME");
    await userEvent.click(within(form).getByRole("button", { name: "Delete customer" }));
    expect(await screen.findByRole("alert", undefined, { timeout: 4000 })).toHaveTextContent(/stopped.*RuntimeError/);
  });
});
