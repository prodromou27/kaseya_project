import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router";
import { expect, it } from "vitest";

import { ConfirmProvider } from "../components/ConfirmDialog";
import { ScriptCollectorsPanel } from "./admin/ScriptCollectorsPanel";
import { DeviceScriptData } from "./inventory/DeviceScriptData";
import { mockFetch } from "../test/utils";

const wrap = (ui: React.ReactNode) => render(
  <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><MemoryRouter><ConfirmProvider>{ui}</ConfirmProvider></MemoryRouter></QueryClientProvider>,
);

it("shows collected script values on the device page", async () => {
  mockFetch({ "GET /api/v1/customers/c1/script-values/": { body: { collectors: [], results: [
    { asset_id: "a1", collector: "BitLocker", state: "collected", executed_at: "2026-11-15T08:00:00Z", fetched_at: "2026-11-16T08:00:00Z",
      values: { BitLockerProtection: { value: "Off", type: "Text" } } },
  ] } } });
  wrap(<DeviceScriptData customerId="c1" assetId="a1" />);
  const card = await screen.findByRole("region", { name: "BitLocker" });
  expect(card).toHaveTextContent("BitLockerProtectionOff");
  expect(card).toHaveTextContent("collected");
});

it("lists script collectors with their allowed variables", async () => {
  mockFetch({
    "GET /api/v1/automation/scripts/": { body: [{ integration_instance: "i1", id: "s1", name: "BitLocker status", category: "Reporting", platforms: ["Windows"], folder: "" }] },
    "GET /api/v1/script-collectors/": { body: [{ id: "c1", integration_instance: "i1", script_external_id: "s1", script_name: "BitLocker status", label: "BitLocker", allowed_variables: ["BitLockerProtection"], enabled: true }] },
  });
  wrap(<ScriptCollectorsPanel />);
  const list = await screen.findByRole("list", { name: "Script collectors" });
  expect(within(list).getByText("BitLockerProtection")).toBeInTheDocument();
  expect(screen.getByRole("option", { name: "BitLocker status (Reporting)" })).toBeInTheDocument();
});

it("adds the Patch state collector with the fixed output variables (PST-01)", async () => {
  const { calls } = mockFetch({
    "GET /api/v1/automation/scripts/": { body: [{ integration_instance: "i1", id: "s9", name: "Patch state", category: "Reporting", platforms: ["Windows"], folder: "" }] },
    "GET /api/v1/script-collectors/": { body: [] },
    "POST /api/v1/script-collectors/": { status: 201, body: {} },
  });
  wrap(<ScriptCollectorsPanel />);
  await userEvent.selectOptions(await screen.findByLabelText("Script"), "i1|s9");
  await userEvent.click(screen.getByRole("checkbox", { name: "Patch state script" }));
  expect(screen.queryByLabelText(/Output variables to keep/)).not.toBeInTheDocument();
  await userEvent.click(screen.getByRole("button", { name: "Add collector" }));
  await waitFor(() => expect(calls.some((c) => c.method === "POST")).toBe(true));
  const body = JSON.parse(String(calls.find((c) => c.method === "POST")?.init?.body));
  expect(body.purpose).toBe("patch_state");
  expect(body.allowed_variables).toContain("RebootPending");
});
