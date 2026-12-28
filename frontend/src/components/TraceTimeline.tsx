import React from "react";
import type { TraceStep } from "../types";

export interface TraceTimelineProps {
  taskId: string | null;
  steps: TraceStep[];
}

export const TraceTimeline: React.FC<TraceTimelineProps> = ({ taskId, steps }) => {
  return (
    <section aria-label="Step trace timeline" className="panel">
      <header className="panel-header">
        <h2>Step Trace</h2>
        {taskId && <span className="badge">{taskId}</span>}
      </header>

      {steps.length === 0 ? (
        <p className="empty-state">No trace steps recorded yet.</p>
      ) : (
        <ol className="trace-list">
          {steps.map((step) => (
            <li key={`${step.step_index}-${step.action_type}`} data-status={step.status}>
              <span className="step-index">#{step.step_index}</span>
              <span className="step-action">{step.action_type}</span>
              {step.target && <code>{step.target}</code>}
              <span className="step-status">{step.status}</span>
              <span className="step-duration">{step.duration_ms.toFixed(1)}ms</span>
              {step.healed && <span className="badge-healed">healed</span>}
              {step.error && <p className="step-error">{step.error}</p>}
            </li>
          ))}
        </ol>
      )}
    </section>
  );
};
