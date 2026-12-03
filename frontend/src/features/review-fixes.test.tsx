import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, within, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router";
import { expect, it, vi } from "vitest";

import { ExportButton } from "./reports/ExportButton";
import { MoveBatchJobs } from "./groups/MoveBatches";
import { customerA, mockFetch, page } from "../test/utils";

it("does not offer an old download after the filter population changes", async () => {
  mockFetch({
    [`POST /api/v1/customers/${customerA.id}/reports/`]: { body: { id: "r1" } },
    "GET /api/v1/reports/r1/": { body: { id: "r1", state: "completed", download_available: true, format: "csv", row_count: 7 } },
  });
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const content = (search: string) => <QueryClientProvider client={client}><ExportButton customer={customerA} reportType="assets" label="Export" filters={{ search }} /></QueryClientProvider>;
  const view = render(content("alpha"));
  await userEvent.click(screen.getByRole("button", { name: "Export" }));
  expect(await screen.findByRole("link", { name: /Download CSV/ })).toHaveAttribute("href", "/api/v1/reports/r1/download/");
  view.rerender(content("beta"));
  expect(screen.queryByRole("link", { name: /Download/ })).not.toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Export" })).toBeEnabled();
});

it("restores a queued job and allows cancelling it after a new page load", async () => {
  const root = `/api/v1/customers/${customerA.id}/group-move-batches/`;
  let state = "queued";
  const batch = () => ({ id: "b1", state, mode: "move", counts: { pending: 2 }, created_at: "2026-12-03T08:00:00Z", cancel_requested: false });
  const { calls } = mockFetch({
    [`GET ${root}`]: () => ({ body: page([batch()]) }),
    [`GET ${root}b1/items/`]: { body: page([{ id: "i1", hostname: "PC1", state: "pending", message: "" }]) },
    [`POST ${root}b1/cancel/`]: () => { state = "cancelled"; return { body: batch() }; },
  });
  const wrap = () => <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><MemoryRouter><MoveBatchJobs customer={customerA} /></MemoryRouter></QueryClientProvider>;
  const first = render(wrap());
  await screen.findByRole("table", { name: "Persistent move jobs" });
  first.unmount();
  render(wrap());
  await userEvent.click(await screen.findByRole("button", { name: "View job results" }));
  const details = screen.getByRole("region", { name: "Persistent move job details" });
  await userEvent.click(within(details).getByRole("button", { name: "Stop after the current device" }));
  expect(await screen.findByText("cancelled")).toBeInTheDocument();
  expect(calls.filter((c) => c.method === "POST").map((c) => c.url)).toEqual([`${root}b1/cancel/`]);
});

it("keeps a late export response associated with its submitted population", async () => {
  let release: (response: Response) => void = () => undefined;
  const pending = new Promise<Response>((resolve) => { release = resolve; });
  vi.stubGlobal("fetch", vi.fn((_input: RequestInfo | URL, init?: RequestInit) => init?.method === "POST"
    ? pending : Promise.resolve(new Response(JSON.stringify({ id: "old", state: "completed", download_available: true, format: "csv", row_count: 7 }), { headers: { "Content-Type": "application/json" } }))));
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const content = (search: string) => <QueryClientProvider client={client}><ExportButton customer={customerA} reportType="assets" label="Export" filters={{ search }} /></QueryClientProvider>;
  const view = render(content("alpha"));
  await userEvent.click(screen.getByRole("button", { name: "Export" }));
  view.rerender(content("beta"));
  release(new Response(JSON.stringify({ id: "old" }), { headers: { "Content-Type": "application/json" } }));
  await waitFor(() => expect(screen.getByRole("button", { name: "Export" })).toBeEnabled());
  expect(screen.queryByRole("link", { name: /Download/ })).not.toBeInTheDocument();
});
