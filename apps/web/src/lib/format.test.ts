import { describe, expect, it } from "vitest";
import { formatPaiseToRupees } from "./format";

describe("formatPaiseToRupees", () => {
  it("formats whole rupees from integer paise", () => {
    expect(formatPaiseToRupees(40000)).toBe("\u20B9400");
    expect(formatPaiseToRupees(0)).toBe("\u20B90");
  });

  it("formats fractional paise accurately without floats", () => {
    expect(formatPaiseToRupees(12550)).toBe("\u20B9125.50");
    expect(formatPaiseToRupees(105)).toBe("\u20B91.05");
  });
});

