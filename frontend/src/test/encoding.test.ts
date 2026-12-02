import { describe, expect, it } from "vitest";

// UTF-8 text decoded as Windows-1252 and saved again ("â€¦" instead of "…", "Â·" instead of "·").
const MOJIBAKE = /\u00e2\u20ac|\u00c2[\u00a0-\u00bf]|\u00c3[\u0080-\u00bf]/;

const sources = import.meta.glob(["../**/*.{ts,tsx,css}", "!./encoding.test.ts"], { query: "?raw", import: "default", eager: true });

describe("source encoding", () => {
  it("has no double-encoded characters in any source file", () => {
    expect(Object.keys(sources).length).toBeGreaterThan(50);
    const bad = Object.entries(sources).filter(([, text]) => MOJIBAKE.test(String(text))).map(([path]) => path);
    expect(bad).toEqual([]);
  });
});
