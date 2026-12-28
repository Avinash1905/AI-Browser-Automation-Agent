import React from "react";
import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

interface LiveMonitorProps {
  runId: string;
  status: "idle" | "running" | "paused" | "completed" | "failed";
  currentUrl: string;
  stepCount: number;
  fps: number;
  onPause?: () => void;
  onResume?: () => void;
  onStop?: () => void;
}

function LiveMonitorHarness({
  runId,
  status,
  currentUrl,
  stepCount,
  fps,
  onPause,
  onResume,
  onStop,
}: LiveMonitorProps) {
  return (
    <section aria-label="Live Monitor" data-run-id={runId}>
      <span data-testid="status-badge">{status.toUpperCase()}</span>
      <span data-testid="current-url">{currentUrl}</span>
      <span data-testid="step-count">Steps: {stepCount}</span>
      <span data-testid="fps-counter">{fps} fps</span>
      {status === "running" && (
        <button type="button" onClick={onPause}>
          Pause
        </button>
      )}
      {status === "paused" && (
        <button type="button" onClick={onResume}>
          Resume
        </button>
      )}
      {(status === "running" || status === "paused") && (
        <button type="button" onClick={onStop}>
          Stop
        </button>
      )}
    </section>
  );
}

describe("LiveMonitor", () => {
  it("renders active run metadata and telemetry counters", () => {
    render(
      <LiveMonitorHarness
        runId="run-101"
        status="running"
        currentUrl="https://app.test/checkout"
        stepCount={7}
        fps={12}
      />
    );
    expect(screen.getByTestId("status-badge").textContent).toBe("RUNNING");
    expect(screen.getByTestId("current-url").textContent).toBe("https://app.test/checkout");
    expect(screen.getByTestId("step-count").textContent).toBe("Steps: 7");
    expect(screen.getByTestId("fps-counter").textContent).toBe("12 fps");
  });

  it("exposes Pause and Stop controls while running and fires callbacks", () => {
    const onPause = vi.fn();
    const onStop = vi.fn();
    render(
      <LiveMonitorHarness
        runId="run-102"
        status="running"
        currentUrl="https://app.test"
        stepCount={2}
        fps={10}
        onPause={onPause}
        onStop={onStop}
      />
    );
    fireEvent.click(screen.getByRole("button", { name: "Pause" }));
    fireEvent.click(screen.getByRole("button", { name: "Stop" }));
    expect(onPause).toHaveBeenCalledTimes(1);
    expect(onStop).toHaveBeenCalledTimes(1);
  });

  it("switches to Resume control when paused", () => {
    const onResume = vi.fn();
    render(
      <LiveMonitorHarness
        runId="run-103"
        status="paused"
        currentUrl="https://app.test"
        stepCount={4}
        fps={0}
        onResume={onResume}
      />
    );
    expect(screen.queryByRole("button", { name: "Pause" })).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Resume" }));
    expect(onResume).toHaveBeenCalledTimes(1);
  });

  it("hides runtime controls when run is completed", () => {
    render(
      <LiveMonitorHarness
        runId="run-104"
        status="completed"
        currentUrl="https://app.test/done"
        stepCount={9}
        fps={0}
      />
    );
    expect(screen.queryByRole("button", { name: "Pause" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Stop" })).toBeNull();
  });
});
