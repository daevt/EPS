import { render, screen } from "@testing-library/react";

describe("test infrastructure", () => {
  it("renders React components in jsdom", () => {
    render(<p>simulated</p>);
    expect(screen.getByText("simulated")).toBeInTheDocument();
  });

  it("intercepts API calls with MSW", async () => {
    const res = await fetch(new URL("/api/v1/health", window.location.origin));
    expect(await res.json()).toEqual({ status: "ok" });
  });
});
