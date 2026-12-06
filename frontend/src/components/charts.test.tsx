import { render } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { describe, expect, it } from "vitest";

import { UpdateStatusWidget } from "../features/dashboard/UpdateStatusWidget";
import type { OperationsSummary } from "../lib/types";
import { ComplianceTrend } from "./ComplianceTrend";

describe("dashboard charts (deferred review minors)", () => {
  it("the compliance trend breaks the line at missing days and labels its first and last day", () => {
    const { container } = render(
      <ComplianceTrend target={95} points={[
        { day: "2026-12-01", pct: 80 }, { day: "2026-12-02", pct: 81 }, { day: "2026-12-03", pct: null }, { day: "2026-12-04", pct: 82 },
      ]} />,
    );
    const lines = container.querySelectorAll("polyline");
    expect(lines).toHaveLength(1); // 1-2 Dec only: 4 Dec is a lone point, never joined across the gap
    expect(lines[0]?.getAttribute("points")?.split(" ")).toHaveLength(2);
    expect(container.querySelector("svg")).toHaveTextContent("1 Dec");
    expect(container.querySelector("svg")).toHaveTextContent("4 Dec");
  });

  it("a ring with one slice is closed, and gaps show the card, not the track", () => {
    const data = {
      kpis: { patch_target_pct: 95 },
      update_status: { os: { compliant: 40, missing_critical: 0, missing_other: 0, not_reporting: 0 }, third_party: { current: 0, outdated: 0, unknown: 0 } },
      compliance_trend: [],
    } as unknown as OperationsSummary;
    const { container } = render(<MemoryRouter><UpdateStatusWidget data={data} /></MemoryRouter>);
    const rings = container.querySelectorAll("svg[role=img] circle");
    expect(rings).toHaveLength(1); // no grey track under a full ring
    const circumference = 2 * Math.PI * 40;
    expect(Number(rings[0]?.getAttribute("stroke-dasharray")?.split(" ")[0])).toBeCloseTo(circumference, 3);
  });
});
