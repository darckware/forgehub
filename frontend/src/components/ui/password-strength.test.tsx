import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { PasswordStrength, isPasswordPolicySatisfied } from "./password-strength";

describe("PasswordStrength", () => {
  it("enforces 12+ chars with upper, lower, digit, and symbol", () => {
    expect(isPasswordPolicySatisfied("short")).toBe(false);
    expect(isPasswordPolicySatisfied("alllowercase123!")).toBe(false);
    expect(isPasswordPolicySatisfied("NoDigitsHere!!")).toBe(false);
    expect(isPasswordPolicySatisfied("NoSymbolHere123")).toBe(false);
    expect(isPasswordPolicySatisfied("Str0ng!Pass1234")).toBe(true);
  });

  it("renders strength label for strong passwords", () => {
    render(<PasswordStrength password="Str0ng!Pass1234" />);
    expect(screen.getByText("password.strength.strong")).toBeInTheDocument();
  });
});
