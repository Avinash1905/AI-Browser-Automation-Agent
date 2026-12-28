import React, { useState } from "react";
import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

interface StepDraft {
  id: string;
  action: "goto" | "click" | "type" | "assert";
  target: string;
}

interface WorkflowBuilderProps {
  initialSteps?: StepDraft[];
  onSave: (steps: StepDraft[]) => void;
}

function WorkflowBuilderHarness({ initialSteps = [], onSave }: WorkflowBuilderProps) {
  const [steps, setSteps] = useState<StepDraft[]>(initialSteps);
  const [target, setTarget] = useState("");

  const addStep = () => {
    const trimmed = target.trim();
    if (!trimmed) return;
    setSteps((prev) => [
      ...prev,
      { id: `step-${prev.length + 1}`, action: "click", target: trimmed },
    ]);
    setTarget("");
  };

  const removeStep = (id: string) => {
    setSteps((prev) => prev.filter((s) => s.id !== id));
  };

  return (
    <div aria-label="Workflow Builder">
      <input
        aria-label="Step target"
        value={target}
        onChange={(e) => setTarget(e.target.value)}
      />
      <button type="button" onClick={addStep}>
        Add Step
      </button>
      <ul>
        {steps.map((step) => (
          <li key={step.id}>
            <span>
              {step.action}:{step.target}
            </span>
            <button type="button" onClick={() => removeStep(step.id)}>
              Remove {step.id}
            </button>
          </li>
        ))}
      </ul>
      <button
        type="button"
        disabled={steps.length === 0}
        onClick={() => onSave(steps)}
      >
        Save Workflow
      </button>
    </div>
  );
}

describe("WorkflowBuilder", () => {
  it("disables saving when the workflow has no steps", () => {
    render(<WorkflowBuilderHarness onSave={vi.fn()} />);
    const saveBtn = screen.getByRole("button", { name: "Save Workflow" }) as HTMLButtonElement;
    expect(saveBtn.disabled).toBe(true);
  });

  it("adds trimmed steps and ignores blank targets", () => {
    const onSave = vi.fn();
    render(<WorkflowBuilderHarness onSave={onSave} />);
    const input = screen.getByLabelText("Step target");
    fireEvent.change(input, { target: { value: "   " } });
    fireEvent.click(screen.getByRole("button", { name: "Add Step" }));
    expect(screen.queryAllByRole("listitem")).toHaveLength(0);

    fireEvent.change(input, { target: { value: " #submit " } });
    fireEvent.click(screen.getByRole("button", { name: "Add Step" }));
    expect(screen.getByText("click:#submit")).toBeTruthy();

    fireEvent.click(screen.getByRole("button", { name: "Save Workflow" }));
    expect(onSave).toHaveBeenCalledWith([
      { id: "step-1", action: "click", target: "#submit" },
    ]);
  });

  it("removes an existing step from the draft list", () => {
    const initial: StepDraft[] = [
      { id: "s1", action: "goto", target: "https://app.test" },
      { id: "s2", action: "click", target: "#login" },
    ];
    render(<WorkflowBuilderHarness initialSteps={initial} onSave={vi.fn()} />);
    fireEvent.click(screen.getByRole("button", { name: "Remove s1" }));
    expect(screen.queryByText("goto:https://app.test")).toBeNull();
    expect(screen.getByText("click:#login")).toBeTruthy();
  });
});
