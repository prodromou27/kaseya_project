/// <reference types="node" />
import { readFileSync } from "node:fs";

import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it } from "vitest";

import { makeMe, mockFetch, page, renderApp } from "../test/utils";

afterEach(() => {
  window.localStorage.removeItem("okp.theme");
  window.localStorage.removeItem("okp.themePending");
  delete document.documentElement.dataset.theme;
});

function routes(theme: string, patch: { status?: number; body?: unknown } = {}) {
  const me = { ...makeMe(), preferences: { theme } };
  return mockFetch({
    "GET /api/v1/auth/me/": { body: me },
    "GET /api/v1/customers/": { body: page([]) },
    "PATCH /api/v1/auth/me/preferences/": { status: patch.status ?? 200, body: patch.body ?? { ...me, preferences: { theme: "dark" } } },
  } as never);
}

describe("theme", () => {
  it("applies the saved theme to the page", async () => {
    routes("dark");
    renderApp("/");
    await screen.findByRole("button", { name: "Switch to light theme" });
    expect(document.documentElement.dataset.theme).toBe("dark");
  });

  it("the toggle switches and saves the theme", async () => {
    const { calls } = routes("light");
    renderApp("/");
    await userEvent.click(await screen.findByRole("button", { name: "Switch to dark theme" }));
    expect(document.documentElement.dataset.theme).toBe("dark");
    await waitFor(() => expect(calls.some((c) => c.method === "PATCH" && c.url === "/api/v1/auth/me/preferences/")).toBe(true));
    const body = JSON.parse(String(calls.find((c) => c.method === "PATCH")?.init?.body));
    expect(body).toEqual({ theme: "dark" });
  });

  it("theme toggle still switches when saving fails", async () => {
    routes("light", { status: 500, body: { error: { code: "server_error", message: "Server error.", request_id: "r" } } });
    renderApp("/");
    await userEvent.click(await screen.findByRole("button", { name: "Switch to dark theme" }));
    expect(document.documentElement.dataset.theme).toBe("dark");
    expect(window.localStorage.getItem("okp.theme")).toBe("dark");
    expect(await screen.findByRole("button", { name: "Switch to light theme" })).toBeInTheDocument();
    await waitFor(() => expect(window.localStorage.getItem("okp.themePending")).toBe("dark"));
  });

  it("unknown stored theme falls back to light", async () => {
    window.localStorage.setItem("okp.theme", "neon");
    const me = makeMe(); // an older server without preferences
    mockFetch({ "GET /api/v1/auth/me/": { body: me }, "GET /api/v1/customers/": { body: page([]) } } as never);
    renderApp("/");
    await screen.findByRole("button", { name: "Switch to dark theme" });
    expect(document.documentElement.dataset.theme).toBe("light");
  });

  it("dark tokens remap tinted backgrounds and their text", () => {
    // vitest runs with css: false (CSS imports are empty), so read the stylesheet itself. Tests run from frontend/.
    const css = readFileSync("src/index.css", "utf8");
    const dark = css.slice(css.indexOf('html[data-theme="dark"]'));
    expect(dark.length).toBeGreaterThan(100);
    for (const token of ["--color-amber-50", "--color-amber-900", "--color-sky-50", "--color-red-50", "--color-emerald-50", "--color-slate-900", "--color-canvas"]) {
      expect(dark).toContain(`${token}:`);
    }
  });
  it("a theme whose save failed is kept after reload and saved again", async () => {
    window.localStorage.setItem("okp.theme", "dark");
    window.localStorage.setItem("okp.themePending", "dark");
    const { calls } = routes("light");
    renderApp("/");
    await screen.findByRole("button", { name: "Switch to light theme" });
    expect(document.documentElement.dataset.theme).toBe("dark");
    await waitFor(() => expect(calls.some((c) => c.method === "PATCH")).toBe(true));
    expect(JSON.parse(String(calls.find((c) => c.method === "PATCH")?.init?.body))).toEqual({ theme: "dark" });
    await waitFor(() => expect(window.localStorage.getItem("okp.themePending")).toBeNull());
  });
});
