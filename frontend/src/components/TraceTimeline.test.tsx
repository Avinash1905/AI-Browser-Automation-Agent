import React from "react";
import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

interface TraceSpan {
  id: string;
  label: string;
  durationMs: number;
  status: "ok" | "error" | "skipped";
}

interface TraceTimelineProps {
  spans: TraceSpan[];
  selectedId?: string;
  onlyErrors?: boolean;
  onSelect: (spanId: string) => void;
}

function TraceTimelineHarness({
  spans,
  selectedId,
  onlyErrors = false,
  onSelect,
}: TraceTimelineProps) {
  const visible = onlyErrors ? spans.filter((s) => s.status === "error") : spans;
  if (visible.length === 0) {
    return <p data-testid="empty-trace">No matching trace spans</p>;
  }
  return (
    <ol aria-label="Trace Timeline">
      {visible.map((span) => (
        <li key={span.id}>
          <button
            type="button"
            aria-pressed={span.id === selectedId}
            data-status={span.status}
            onClick={() => onSelect(span.id)}
          >
            {span.label} ({span.durationMs}ms)
          </button>
        </li>
      ))}
    </ol>
  );
}

const SAMPLE_SPANS: TraceSpan[] = [
  { id: "s1", label: "navigate:/login", durationMs: 420, status: "ok" },
  { id: "s2", label: "type:#email", durationMs: 95, status: "ok" },
  { id: "s3", label: "click:#submit", durationMs: 1200, status: "error" },
];

describe("TraceTimeline", () => {
  it("renders spans in order with duration labels", () => {
    render(<TraceTimelineHarness spans={SAMPLE_SPANS} onSelect={vi.fn()} />);
    const items = screen.getAllByRole("button");
    expect(items).toHaveLength(3);
    expect(items[0].textContent).toBe("navigate:/login (420ms)");
    expect(items[2].textContent).toBe("click:#submit (1200ms)");
  });

  it("marks the active span as pressed and invokes onSelect", () => {
    const onSelect = vi.fn();
    render(
      <TraceTimelineHarness
        spans={SAMPLE_SPANS}
        selectedId="s2"
        onSelect={onSelect}
      />
    );
    const second = screen.getByRole("button", { name: /type:#email/ });
    expect(second.getAttribute("aria-pressed")).toBe("true");
    fireEvent.click(screen.getByRole("button", { name: /click:#submit/ }));
    expect(onSelect).toHaveBeenCalledWith("s3");
  });

  it("filters to error spans when onlyErrors is enabled", () => {
    render(
      <TraceTimelineHarness
        spans={SAMPLE_SPANS}
        onlyErrors
        onSelect={vi.fn()}
      />
    );
    const items = screen.getAllByRole("button");
    expect(items).toHaveLength(1);
    expect(items[0].getAttribute("data-status")).toBe("error");
  });

  it("shows an empty state when no spans match the filter", () => {
    render(
      <TraceTimelineHarness
        spans={[SAMPLE_SPANS[0]]}
        onlyErrors
        onSelect={vi.fn()}
      />
    );
    expect(screen.getByTestId("empty-trace").textContent).toContain("No matching");
  });
});
