import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { AvatarPicker } from "./avatar-picker";

describe("AvatarPicker", () => {
  it("renders username initial when value is null and omits remove button", () => {
    render(<AvatarPicker username="marcelo" value={null} onChange={vi.fn()} />);
    expect(screen.getByText("M")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /remove|remover/i })).not.toBeInTheDocument();
  });

  it("renders image preview and allows removing photo", () => {
    const onChange = vi.fn();
    const { container } = render(
      <AvatarPicker username="marcelo" value="data:image/png;base64,AA==" onChange={onChange} />,
    );
    expect(container.querySelector("img")?.getAttribute("src")).toBe("data:image/png;base64,AA==");

    const removeBtn = screen.getByRole("button", { name: /remove|remover/i });
    fireEvent.click(removeBtn);
    expect(onChange).toHaveBeenCalledWith(null);
  });

  it("calls onError when dropping a non-image file", () => {
    const onError = vi.fn();
    render(<AvatarPicker username="marcelo" value={null} onChange={vi.fn()} onError={onError} />);

    const dropZone = screen.getByTestId("avatar-picker");
    const txtFile = new File(["hello"], "note.txt", { type: "text/plain" });
    fireEvent.drop(dropZone, { dataTransfer: { files: [txtFile] } });
    expect(onError).toHaveBeenCalledTimes(1);
  });
});
