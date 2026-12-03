import type { Routes } from "./utils";

/** Explicit server-job response fixtures; no browser-side execution of individual moves. */
export function moveBatchRoutes(customerId: string, names = ["PC1", "PC2"], message = "Moved in VSA X", stopped = false): Routes {
  const root = `/api/v1/customers/${customerId}/group-move-batches/`;
  const job = { id: "batch-1", mode: "move", state: stopped ? "failed" : "completed", counts: { succeeded: names.length },
    requested_by: "admin@example.test", created_at: "2026-12-03T08:00:00Z", cancel_requested: false,
    error_code: stopped ? "verification_required" : "" };
  return {
    [`GET ${root}`]: { body: { count: 0, results: [], next: null, previous: null } },
    [`POST ${root}`]: { status: 202, body: job },
    [`GET ${root}batch-1/`]: { body: job },
    [`GET ${root}batch-1/items/`]: { body: { count: names.length, results: names.map((hostname, i) => ({
      id: `bi-${i}`, hostname, state: stopped ? "failed" : "succeeded", message,
    })), next: null, previous: null } },
  };
}
