import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";

import { makeMe, mockFetch, page, renderApp } from "../test/utils";

const saved = {
  enabled: true, host: "smtp.example.test", port: 587, security: "starttls", username: "portal@example.test",
  from_address: "portal@example.test", has_password: true, updated_at: "2026-12-03T10:00:00Z", updated_by: "admin@example.test",
};

function routes(over: Record<string, unknown> = {}) {
  const admin = makeMe({ is_super_admin: true, global_capabilities: ["system.manage", "system.cross_customer", "system.audit.read"] });
  return mockFetch({
    "GET /api/v1/auth/me/": { body: admin },
    "GET /api/v1/customers/": { body: page([]) },
    "GET /api/v1/system/smtp/": { body: saved },
    "PATCH /api/v1/system/smtp/": { body: saved },
    "POST /api/v1/system/smtp/test/": { body: { sent: true } },
    ...over,
  } as never);
}

describe("email (SMTP) settings", () => {
  it("loads the settings and shows that a password is saved without revealing it", async () => {
    routes();
    renderApp("/admin?tab=email");
    const form = await screen.findByRole("form", { name: "Email (SMTP) settings" });
    expect(within(form).getByLabelText("Server")).toHaveValue("smtp.example.test");
    const pw = within(form).getByLabelText("Password");
    expect(pw).toHaveValue("");
    expect(pw).toHaveAttribute("type", "password");
    expect(pw).toHaveAttribute("placeholder", "Saved – leave empty to keep");
  });

  it("an empty password is not sent, so the stored one is kept", async () => {
    const { calls } = routes();
    renderApp("/admin?tab=email");
    const form = await screen.findByRole("form", { name: "Email (SMTP) settings" });
    const host = within(form).getByLabelText("Server");
    await userEvent.clear(host);
    await userEvent.type(host, "relay.example.test");
    await userEvent.click(within(form).getByRole("button", { name: "Save" }));
    const patch = calls.find((c) => c.method === "PATCH" && c.url === "/api/v1/system/smtp/");
    const body = JSON.parse(String(patch?.init?.body));
    expect(body.host).toBe("relay.example.test");
    expect(body).not.toHaveProperty("password");
    await userEvent.type(within(form).getByLabelText("Password"), "new-pass");
    await userEvent.click(within(form).getByRole("button", { name: "Save" }));
    const last = calls.filter((c) => c.method === "PATCH").at(-1);
    expect(JSON.parse(String(last?.init?.body)).password).toBe("new-pass");
  });

  it("removes the saved password only when asked", async () => {
    const { calls } = routes({ "PATCH /api/v1/system/smtp/": { body: { ...saved, has_password: false } } });
    renderApp("/admin?tab=email");
    const form = await screen.findByRole("form", { name: "Email (SMTP) settings" });
    const remove = within(form).getByRole("checkbox", { name: "Remove the saved password" });
    await userEvent.click(remove);
    expect(within(form).getByLabelText("Password")).toBeDisabled();
    await userEvent.click(within(form).getByRole("button", { name: "Save" }));
    const patch = calls.find((c) => c.method === "PATCH" && c.url === "/api/v1/system/smtp/");
    const body = JSON.parse(String(patch?.init?.body));
    expect(body.clear_password).toBe(true);
    expect(body).not.toHaveProperty("password");
    // Once removed there is nothing left to remove.
    expect(await within(form).findByLabelText("Password")).toHaveAttribute("placeholder", "Not set");
    expect(within(form).queryByRole("checkbox", { name: "Remove the saved password" })).not.toBeInTheDocument();
  });

  it("sends a test email and shows the result or the reason", async () => {
    const { calls } = routes();
    renderApp("/admin?tab=email");
    const form = await screen.findByRole("form", { name: "Email (SMTP) settings" });
    await userEvent.click(within(form).getByRole("button", { name: "Send test email" }));
    expect(calls.some((c) => c.method === "POST" && c.url === "/api/v1/system/smtp/test/")).toBe(true);
    expect(await screen.findByText(/Test email sent to your address/)).toBeInTheDocument();
  });

  it("shows why a test email failed", async () => {
    routes({
      "POST /api/v1/system/smtp/test/": { status: 400, body: { error: { code: "validation_error", message: "The request was invalid.", details: { detail: "The test email could not be sent: SMTPAuthenticationError (server code 535)." } } } },
    });
    renderApp("/admin?tab=email");
    const form = await screen.findByRole("form", { name: "Email (SMTP) settings" });
    await userEvent.click(within(form).getByRole("button", { name: "Send test email" }));
    expect(await within(form).findByRole("alert")).toHaveTextContent("SMTPAuthenticationError");
  });
});
