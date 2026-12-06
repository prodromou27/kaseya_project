import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { donutGroups, ReportChart } from "./ReportChart";

const many = (n: number) => Array.from({ length: n }, (_, i) => ({ value: `v${i}`, count: n - i }));

describe("ReportChart (others)", () => {
  it("folds the 8th slice on into (others), merging the backend's own (others) group", () => {
    const out = donutGroups([...many(10), { value: "(others)", count: 5 }]);
    expect(out).toHaveLength(8);
    expect(out.filter((g) => g.value === "(others)")).toEqual([{ value: "(others)", count: 3 + 2 + 1 + 5 }]);
  });

  it("names the rest (others), so a real value Other stays its own group", () => {
    render(<ReportChart groups={[{ value: "Other", count: 4 }, ...many(9)]} chart="donut" label="Kind" truncated />);
    const legend = screen.getByRole("list", { name: "Legend" });
    expect(legend).toHaveTextContent("Other");
    expect(legend).toHaveTextContent("(others)");
    expect(screen.getByText(/the rest are counted as \(others\)/)).toBeInTheDocument();
  });
});
