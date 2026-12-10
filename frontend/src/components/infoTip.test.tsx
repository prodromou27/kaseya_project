import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import { InfoTip } from "./InfoTip";

describe("hints open without a mouse (HINT-01)", () => {
  it("opens on click and keyboard, and closes on Escape or a click elsewhere", async () => {
    const user = userEvent.setup();
    render(<div><InfoTip label="About offline">Not seen for 7 days</InfoTip><p>outside</p></div>);
    const button = screen.getByRole("button", { name: "About offline" });
    expect(screen.queryByRole("note")).toBeNull();
    expect(button).toHaveAttribute("aria-expanded", "false");

    await user.click(button);
    expect(screen.getByRole("note")).toHaveTextContent("Not seen for 7 days");
    expect(button).toHaveAttribute("aria-expanded", "true");
    expect(button).toHaveAccessibleDescription("Not seen for 7 days");

    await user.keyboard("{Escape}");
    expect(screen.queryByRole("note")).toBeNull();
    expect(button).toHaveFocus();

    await user.keyboard("{Enter}");
    expect(screen.getByRole("note")).toBeInTheDocument();
    await user.click(screen.getByText("outside"));
    expect(screen.queryByRole("note")).toBeNull();

    await user.click(button);
    await user.click(button);
    expect(screen.queryByRole("note")).toBeNull();
  });
});
