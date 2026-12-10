import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useState } from "react";
import { describe, expect, it } from "vitest";

import { ConfirmProvider, useConfirm, type ConfirmOptions } from "./ConfirmDialog";

function Harness({ options }: { options: ConfirmOptions }) {
  const confirm = useConfirm();
  const [result, setResult] = useState("none");
  return (
    <>
      <button type="button" onClick={async () => setResult(String(await confirm(options)))}>Remove</button>
      <output aria-label="result">{result}</output>
    </>
  );
}

const show = (options: ConfirmOptions) => render(<ConfirmProvider><Harness options={options} /></ConfirmProvider>);
const BASIC: ConfirmOptions = { title: "Remove the credentials for DM?", message: "Syncs stop until new ones are set.", confirmLabel: "Remove credentials", danger: true };

describe("ConfirmDialog (CONFIRM-01)", () => {
  it("asks in the page, focuses Cancel and resolves true on confirm", async () => {
    show(BASIC);
    await userEvent.click(screen.getByRole("button", { name: "Remove" }));
    const dialog = screen.getByRole("alertdialog", { name: "Remove the credentials for DM?" });
    expect(dialog).toHaveAttribute("aria-modal", "true");
    expect(dialog).toHaveAccessibleDescription("Syncs stop until new ones are set.");
    expect(screen.getByRole("button", { name: "Cancel" })).toHaveFocus();
    expect(screen.getByRole("button", { name: "Remove credentials" })).toHaveClass("btn-danger");
    await userEvent.click(screen.getByRole("button", { name: "Remove credentials" }));
    expect(screen.queryByRole("alertdialog")).not.toBeInTheDocument();
    expect(screen.getByLabelText("result")).toHaveTextContent("true");
    expect(screen.getByRole("button", { name: "Remove" })).toHaveFocus();
  });

  it("Escape and Cancel resolve false", async () => {
    show(BASIC);
    await userEvent.click(screen.getByRole("button", { name: "Remove" }));
    await userEvent.keyboard("{Escape}");
    expect(screen.queryByRole("alertdialog")).not.toBeInTheDocument();
    expect(screen.getByLabelText("result")).toHaveTextContent("false");
    await userEvent.click(screen.getByRole("button", { name: "Remove" }));
    await userEvent.click(screen.getByRole("button", { name: "Cancel" }));
    expect(screen.getByLabelText("result")).toHaveTextContent("false");
  });

  it("keeps Tab inside the window", async () => {
    show(BASIC);
    await userEvent.click(screen.getByRole("button", { name: "Remove" }));
    await userEvent.tab();
    expect(screen.getByRole("button", { name: "Remove credentials" })).toHaveFocus();
    await userEvent.tab();
    expect(screen.getByRole("button", { name: "Cancel" })).toHaveFocus();
  });

  it("can require the name to be typed, exactly", async () => {
    show({ ...BASIC, typeToConfirm: "DM" });
    await userEvent.click(screen.getByRole("button", { name: "Remove" }));
    const go = screen.getByRole("button", { name: "Remove credentials" });
    const input = screen.getByLabelText("Type DM to confirm");
    expect(input).toHaveFocus();
    expect(go).toBeDisabled();
    await userEvent.type(input, "dm");
    expect(go).toBeDisabled();
    await userEvent.clear(input);
    await userEvent.type(input, "DM{Enter}");
    expect(screen.getByLabelText("result")).toHaveTextContent("true");
  });
});
