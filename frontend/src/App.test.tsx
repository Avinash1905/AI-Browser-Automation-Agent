import "@testing-library/jest-dom/vitest";
import { fireEvent, render, screen } from "@testing-library/react";
import React from "react";
import { describe, expect, it } from "vitest";
import { App } from "./App";

describe("AIBA Operator Console", () => {
  it("renders live monitor and step trace by default", () => {
    render(<App />);
    expect(screen.getByText("AIBA Operator Console")).toBeInTheDocument();
    expect(screen.getByLabelText("Live browser monitor")).toBeInTheDocument();
    expect(screen.getByLabelText("Step trace timeline")).toBeInTheDocument();
    expect(screen.getByText("healed")).toBeInTheDocument();
  });

  it("creates a new workflow from the workflow builder tab", () => {
    render(<App />);
    fireEvent.click(screen.getByRole("button", { name: "Workflows" }));
    fireEvent.change(screen.getByLabelText("Workflow Name"), {
      target: { value: "Daily Price Check" },
    });
    fireEvent.change(screen.getByLabelText("Target Selector or URL"), {
      target: { value: "https://shop.example.com" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Save Workflow" }));
    expect(screen.getByText("Daily Price Check")).toBeInTheDocument();
  });

  it("filters locators in the locator inspector", () => {
    render(<App />);
    fireEvent.click(screen.getByRole("button", { name: "Locators" }));
    expect(screen.getByText("#checkout-btn")).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText("Filter locators"), {
      target: { value: "nonexistent" },
    });
    expect(screen.getByText("No locators match the current filter.")).toBeInTheDocument();
  });

  it("approves pending high-risk requests in the approval queue", () => {
    render(<App />);
    fireEvent.click(screen.getByRole("button", { name: /Approvals \(1\)/ }));
    fireEvent.click(screen.getByRole("button", { name: "Approve" }));
    expect(screen.getByText("0 pending")).toBeInTheDocument();
  });
});
