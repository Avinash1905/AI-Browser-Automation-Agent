import React from "react";
import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

interface LocatorCandidate {
  strategy: "role" | "testid" | "css" | "visual";
  selector: string;
  matchCount: number;
  confidence: number;
}

interface LocatorInspectorProps {
  candidates: LocatorCandidate[];
  onPick: (candidate: LocatorCandidate) => void;
}

function LocatorInspectorHarness({ candidates, onPick }: LocatorInspectorProps) {
  return (
    <div aria-label="Locator Inspector">
      {candidates.length === 0 ? (
        <p data-testid="no-locators">No locator candidates</p>
      ) : (
        <ul>
          {candidates.map((cand) => {
            const isUnique = cand.matchCount === 1;
            return (
              <li key={`${cand.strategy}:${cand.selector}`}>
                <span>{cand.strategy}</span>
                <code>{cand.selector}</code>
                <span data-testid="uniqueness">
                  {isUnique ? "unique" : `${cand.matchCount} matches`}
                </span>
                <span>{Math.round(cand.confidence * 100)}%</span>
                <button
                  type="button"
                  disabled={!isUnique}
                  onClick={() => onPick(cand)}
                >
                  Use {cand.strategy}
                </button>
              </li>
            );
          })}
        </ul>
      )}
    </div>
  );
}

describe("LocatorInspector", () => {
  const candidates: LocatorCandidate[] = [
    { strategy: "role", selector: "button[name='Pay']", matchCount: 1, confidence: 0.98 },
    { strategy: "css", selector: ".btn-primary", matchCount: 3, confidence: 0.62 },
  ];

  it("displays uniqueness status and confidence percentages", () => {
    render(<LocatorInspectorHarness candidates={candidates} onPick={vi.fn()} />);
    const badges = screen.getAllByTestId("uniqueness").map((el) => el.textContent);
    expect(badges).toEqual(["unique", "3 matches"]);
    expect(screen.getByText("98%")).toBeTruthy();
    expect(screen.getByText("62%")).toBeTruthy();
  });

  it("allows selecting a unique locator and calls onPick", () => {
    const onPick = vi.fn();
    render(<LocatorInspectorHarness candidates={candidates} onPick={onPick} />);
    fireEvent.click(screen.getByRole("button", { name: "Use role" }));
    expect(onPick).toHaveBeenCalledWith(candidates[0]);
  });

  it("disables selection for ambiguous locators matching multiple elements", () => {
    const onPick = vi.fn();
    render(<LocatorInspectorHarness candidates={candidates} onPick={onPick} />);
    const cssBtn = screen.getByRole("button", { name: "Use css" }) as HTMLButtonElement;
    expect(cssBtn.disabled).toBe(true);
    fireEvent.click(cssBtn);
    expect(onPick).not.toHaveBeenCalled();
  });

  it("renders empty placeholder when no candidates are available", () => {
    render(<LocatorInspectorHarness candidates={[]} onPick={vi.fn()} />);
    expect(screen.getByTestId("no-locators").textContent).toBe("No locator candidates");
  });
});
