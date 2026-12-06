import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";

import type { Customer, CustomerDeletion } from "../lib/types";
import { customerA, makeMe, mockFetch, page, renderApp } from "../test/utils";

const archived: Customer = { ...customerA, status: "archived" };
const job = (over: Partial<CustomerDeletion>): CustomerDeletion => ({
  id: "d1", state: "queued", step: "", done_models: 0, total_models: 57, error: "", created_at: "2026-12-04T10:00:00Z", finished_at: null, ...over,
});

type Opts = { superAdmin?: boolean; fail?: boolean; existing?: CustomerDeletion; broken?: boolean };
const NOT_FOUND = { status: 404, body: { error: { code: "not_found", message: "Not found.", details: {}, request_id: "r" } } };

function routes(customer: Customer, opts: Opts = { superAdmin: true }) {
  let polls = 0;
  let started = false;
  return mockFetch({
    "GET /api/v1/auth/me/": { body: makeMe(opts.superAdmin ? { is_super_admin: true, global_role: "super_admin" } : {}) },
    "GET /api/v1/customers/": { body: page([customer]) },
    [`GET /api/v1/customers/${customer.id}/`]: { body: customer },
    [`POST /api/v1/customers/${customer.id}/delete/`]: (init?: RequestInit) => {
      const body = JSON.parse(String(init?.body));
      if (body.confirm_code === customer.code) started = true;
      return body.confirm_code === customer.code ? { status: 202, body: job({}) } : { status: 400, body: { error: { code: "validation_error", message: "Invalid input.", details: {}, request_id: "r" } } };
    },
    [`GET /api/v1/customers/${customer.id}/deletion/`]: () => {
      if (opts.broken) return { status: 500, body: { error: { code: "server_error", message: "Server error.", details: {}, request_id: "r" } } };
      if (!started) return opts.existing ? { body: opts.existing } : NOT_FOUND;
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

  it("shows a delete already under way when the page is opened again", async () => {
    routes(archived, { superAdmin: true, existing: job({ state: "running", step: "assets", done_models: 20 }) });
    await openDetails();
    expect(await screen.findByRole("progressbar", { name: "Deleting ACME" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Delete permanently" })).not.toBeInTheDocument();
  });

  it("offers to try again after a failed delete", async () => {
    const { calls } = routes(archived, { superAdmin: true, existing: job({ state: "failed", error: "RuntimeError", done_models: 30 }) });
    await openDetails();
    expect(await screen.findByRole("alert")).toHaveTextContent(/stopped.*RuntimeError/);
    await userEvent.click(screen.getByRole("button", { name: "Try again" }));
    const form = screen.getByRole("form", { name: "Delete ACME permanently" });
    await userEvent.type(within(form).getByLabelText(/Type the customer code/), "ACME");
    await userEvent.click(within(form).getByRole("button", { name: "Delete customer" }));
    await waitFor(() => expect(calls.some((c) => c.method === "POST")).toBe(true));
    expect(await screen.findByRole("progressbar", { name: "Deleting ACME" })).toBeInTheDocument();
  });

  it("stops asking for progress when the server answers with an error", async () => {
    const { calls } = routes(archived, { superAdmin: true, broken: true });
    await openDetails();
    expect(await screen.findByRole("alert")).toHaveTextContent("Server error.");
    await new Promise((r) => setTimeout(r, 2500));
    expect(calls.filter((c) => c.url.endsWith("/deletion/")).length).toBe(1);
  }, 8000);
});
