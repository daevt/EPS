/** T136 — shared components: money formatting, problem text, pending never "paid",
 * accessible labels and error descriptions, file hints. */
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useState } from "react";
import { describe, expect, it, vi } from "vitest";
import { ApiError } from "../api/client";
import { makeAttempt } from "../test/fixtures";
import { ConfirmDialog } from "./ConfirmDialog";
import { Field, inputClass } from "./Field";
import { FileUpload } from "./FileUpload";
import { Money, formatVnd } from "./Money";
import { PaymentStatus } from "./PaymentStatus";
import { ProblemAlert } from "./ProblemAlert";
import { StateBadge } from "./StateBadge";

const nbsp = (s: string) => s.replace(/\s/g, " ");

describe("Money", () => {
  it("formats whole VND with vi-VN grouping", () => {
    expect(nbsp(formatVnd(2_500_000))).toBe("2.500.000 ₫");
    render(<Money amount={1000} />);
    expect(nbsp(screen.getByText(/1\.000/).textContent ?? "")).toBe("1.000 ₫");
  });
  it("refuses non-integer amounts", () => {
    expect(formatVnd(1.5)).toBe("invalid amount");
  });
});

describe("ProblemAlert", () => {
  it("maps problem codes to human text and shows the correlation id", () => {
    const error = new ApiError({ status: 409, code: "PAYOUT_RESERVED", correlationId: "abc-123" });
    render(<ProblemAlert error={error} />);
    expect(screen.getByRole("alert")).toHaveTextContent("A payout is already reserved");
    expect(screen.getByRole("alert")).toHaveTextContent("abc-123");
  });
  it("falls back to the server detail for unknown codes", () => {
    render(<ProblemAlert error={new ApiError({ status: 409, code: "NEW_CODE", detail: "Server says no" })} />);
    expect(screen.getByRole("alert")).toHaveTextContent("Server says no");
  });
});

describe("PaymentStatus", () => {
  it.each(["PENDING", "UNKNOWN"] as const)("%s is awaiting confirmation, never paid", (status) => {
    render(<PaymentStatus status={{ current_attempt: makeAttempt({ status }), is_pending: true }} />);
    const box = screen.getByTestId("payment-status");
    expect(box).toHaveTextContent("Awaiting provider confirmation — ref PAY-ABC123");
    expect(box).not.toHaveTextContent(/paid/i);
  });
  it("only SUCCEEDED reads confirmed; FAILED says no money moved", () => {
    const { rerender } = render(
      <PaymentStatus status={{ current_attempt: makeAttempt({ status: "SUCCEEDED" }), is_pending: false }} />,
    );
    expect(screen.getByTestId("payment-status")).toHaveTextContent("Confirmed by the provider");
    rerender(<PaymentStatus status={{ current_attempt: makeAttempt({ status: "FAILED" }), is_pending: false }} />);
    expect(screen.getByTestId("payment-status")).toHaveTextContent("no money moved");
  });
});

describe("Field", () => {
  it("links label, hint and error via aria-describedby", () => {
    render(
      <Field label="Amount" hint="Digits only." error="Too small">
        {(p) => <input {...p} className={inputClass} />}
      </Field>,
    );
    const input = screen.getByLabelText("Amount");
    expect(input).toHaveAttribute("aria-invalid", "true");
    expect(input).toHaveAccessibleDescription("Digits only. Too small");
  });
});

describe("FileUpload", () => {
  function Harness() {
    const [files, setFiles] = useState<File[]>([]);
    return <FileUpload files={files} onChange={setFiles} required />;
  }
  it("shows limits and warns about too many files (backend still decides)", async () => {
    render(<Harness />);
    const input = screen.getByLabelText(/Evidence files \(at least one required\)/);
    expect(input).toHaveAccessibleDescription(/Up to 5 files, 10 MB each/);
    const files = Array.from({ length: 6 }, (_, i) => new File(["x"], `f${i}.txt`, { type: "text/plain" }));
    await userEvent.upload(input, files);
    expect(screen.getByText("At most 5 files can be attached.")).toBeInTheDocument();
  });
});

describe("ConfirmDialog and StateBadge", () => {
  it("confirms or cancels", async () => {
    const onConfirm = vi.fn();
    const onCancel = vi.fn();
    render(
      <ConfirmDialog open title="Release?" confirmLabel="Release" onConfirm={onConfirm} onCancel={onCancel}>
        body
      </ConfirmDialog>,
    );
    expect(screen.getByRole("dialog", { name: "Release?" })).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Release" }));
    await userEvent.click(screen.getByRole("button", { name: "Cancel" }));
    expect(onConfirm).toHaveBeenCalledOnce();
    expect(onCancel).toHaveBeenCalledOnce();
  });
  it("labels states", () => {
    render(<StateBadge state="RELEASE_PENDING" />);
    expect(screen.getByText("Release pending")).toBeInTheDocument();
  });
});
