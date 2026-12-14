import { describe, expect, it } from "vitest";
import { generateStrongPassword } from "./passwordGenerator";

describe("generateStrongPassword", () => {
  it("generates a 16-character password by default with all required classes", () => {
    const pw = generateStrongPassword();
    expect(pw).toHaveLength(16);
    expect(pw).toMatch(/[A-Z]/);
    expect(pw).toMatch(/[a-z]/);
    expect(pw).toMatch(/[2-9]/);
    expect(pw).toMatch(/[!@#$%&*?-_]/);
    expect(pw).not.toMatch(/[IOl01]/);
  });

  it("enforces a minimum length of 12", () => {
    expect(generateStrongPassword(6)).toHaveLength(12);
    expect(generateStrongPassword(24)).toHaveLength(24);
  });

  it("produces distinct passwords across calls", () => {
    const seen = new Set(Array.from({ length: 10 }, () => generateStrongPassword()));
    expect(seen.size).toBe(10);
  });
});
