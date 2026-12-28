import React, { useState } from "react";
import type { WorkflowRecord, WorkflowStep } from "../types";

export interface WorkflowBuilderProps {
  workflows: WorkflowRecord[];
  onCreateWorkflow: (name: string, steps: WorkflowStep[]) => void;
  onRunWorkflow?: (workflowId: string) => void;
}

export const WorkflowBuilder: React.FC<WorkflowBuilderProps> = ({
  workflows,
  onCreateWorkflow,
  onRunWorkflow,
}) => {
  const [name, setName] = useState("");
  const [target, setTarget] = useState("");
  const [actionType, setActionType] = useState("navigate");

  const handleSubmit = (event: React.FormEvent) => {
    event.preventDefault();
    const trimmed = name.trim();
    if (!trimmed) {
      return;
    }
    const step: WorkflowStep = {
      name: `${actionType}_step`,
      action_type: actionType,
      target: target.trim() || undefined,
    };
    onCreateWorkflow(trimmed, [step]);
    setName("");
    setTarget("");
  };

  return (
    <section aria-label="Workflow builder" className="panel">
      <header className="panel-header">
        <h2>Workflow Builder</h2>
      </header>

      <form onSubmit={handleSubmit} className="workflow-form">
        <label>
          Workflow Name
          <input
            type="text"
            value={name}
            placeholder="e.g. Price Sync"
            onChange={(e) => setName(e.target.value)}
          />
        </label>
        <label>
          First Action
          <select value={actionType} onChange={(e) => setActionType(e.target.value)}>
            <option value="navigate">navigate</option>
            <option value="click">click</option>
            <option value="type">type</option>
            <option value="extract">extract</option>
          </select>
        </label>
        <label>
          Target Selector or URL
          <input
            type="text"
            value={target}
            placeholder="https://example.com or #submit"
            onChange={(e) => setTarget(e.target.value)}
          />
        </label>
        <button type="submit">Save Workflow</button>
      </form>

      {workflows.length === 0 ? (
        <p className="empty-state">No workflows defined yet.</p>
      ) : (
        <ul className="workflow-list">
          {workflows.map((wf) => (
            <li key={wf.workflow_id}>
              <div>
                <strong>{wf.name}</strong> ({wf.steps.length} steps)
              </div>
              {onRunWorkflow && (
                <button type="button" onClick={() => onRunWorkflow(wf.workflow_id)}>
                  Run
                </button>
              )}
            </li>
          ))}
        </ul>
      )}
    </section>
  );
};
