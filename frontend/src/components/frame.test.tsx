import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router";
import { describe, expect, it } from "vitest";

import { CommandBar, KpiTile, StatusIcon, Widget } from "./frame";

const inRouter = (ui: React.ReactNode) => render(<MemoryRouter>{ui}</MemoryRouter>);

describe("frame components (FRM-04)", () => {
  it("StatusIcon always has a text label", () => {
    render(<><StatusIcon status="ok" label="Read" /><StatusIcon status="fail" label="Failed" /><StatusIcon status="unknown" label="Not read yet" /></>);
    const icons = screen.getAllByRole("img");
    expect(icons.map((i) => i.getAttribute("aria-label"))).toEqual(["Read", "Failed", "Not read yet"]);
    expect(icons[0]).toHaveTextContent("✓");
    expect(icons[1]).toHaveTextContent("✕");
    expect(icons[2]).toHaveTextContent("?");
  });

  it("a decorative StatusIcon is hidden when its words are written beside it", () => {
    render(<span><StatusIcon status="warn" label="Incomplete" decorative />Incomplete</span>);
    expect(screen.queryByRole("img")).not.toBeInTheDocument();
    expect(screen.getByTitle("Incomplete")).toHaveAttribute("aria-hidden", "true");
  });

  it("Widget renders title, options menu and View details link", async () => {
    let picked = "";
    inRouter(
      <Widget title="Patching" detailsTo="/windows-updates" menu={[{ label: "Refresh", onSelect: () => { picked = "refresh"; } }]}>
        <p>body</p>
      </Widget>,
    );
    const card = screen.getByRole("region", { name: "Patching" });
    expect(within(card).getByRole("heading", { level: 2, name: "Patching" })).toBeInTheDocument();
    expect(within(card).getByRole("link", { name: "View details" })).toHaveAttribute("href", "/windows-updates");
    await userEvent.click(within(card).getByRole("button", { name: "Patching options" }));
    await userEvent.click(within(card).getByRole("menuitem", { name: "Refresh" }));
    expect(picked).toBe("refresh");
    expect(within(card).queryByRole("menu")).not.toBeInTheDocument();
  });

  it("Widget without menu or details has neither", () => {
    inRouter(<Widget title="History"><p>body</p></Widget>);
    const card = screen.getByRole("region", { name: "History" });
    expect(within(card).queryByRole("button")).not.toBeInTheDocument();
    expect(within(card).queryByRole("link")).not.toBeInTheDocument();
  });

  it("KpiTile links when given to", () => {
    inRouter(<><KpiTile label="Devices" value={961} to="/assets" status="ok" /><KpiTile label="Critical updates" value={4} hint="on 3 devices" /></>);
    const link = screen.getByRole("link", { name: /Devices/ });
    expect(link).toHaveAttribute("href", "/assets");
    expect(link).toHaveTextContent("961");
    expect(within(link).getByRole("img", { name: "Fine" })).toBeInTheDocument();
    expect(screen.getByText("Critical updates").closest("a")).toBeNull();
    expect(screen.getByText("on 3 devices")).toBeInTheDocument();
  });

  it("CommandBar is a labelled toolbar", () => {
    render(<CommandBar><button type="button">Export</button></CommandBar>);
    expect(within(screen.getByRole("toolbar", { name: "Page commands" })).getByRole("button", { name: "Export" })).toBeInTheDocument();
  });
});
