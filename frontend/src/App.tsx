import React, { useState } from "react";
import { ApprovalQueue } from "./components/ApprovalQueue";
import { LiveMonitor } from "./components/LiveMonitor";
import { LocatorInspector } from "./components/LocatorInspector";
import { TraceTimeline } from "./components/TraceTimeline";
import { WorkflowBuilder } from "./components/WorkflowBuilder";
import type {
  ApprovalItem,
  BrowserSession,
  LocatorHealth,
  TraceStep,
  WorkflowRecord,
  WorkflowStep,
} from "./types";

type TabId = "monitor" | "workflows" | "locators" | "approvals";

const INITIAL_SESSIONS: BrowserSession[] = [
  {
    session_id: "sess_demo_001",
    status: "ready",
    browser_type: "chromium",
    headless: true,
    viewport_width: 1280,
    viewport_height: 720,
    current_url: "https://example.com",
    title: "Example Domain",
    created_at: "2026-01-01T00:00:00Z",
    updated_at: "2026-01-01T00:00:00Z",
  },
];

const INITIAL_TRACE: TraceStep[] = [
  {
    step_index: 0,
    action_type: "navigate",
    target: "https://example.com",
    status: "succeeded",
    duration_ms: 42.3,
    healed: false,
    error: null,
    timestamp: "2026-01-01T00:00:01Z",
  },
  {
    step_index: 1,
    action_type: "click",
    target: "#checkout-btn",
    status: "succeeded",
    duration_ms: 18.7,
    healed: true,
    error: null,
    timestamp: "2026-01-01T00:00:02Z",
  },
];

const INITIAL_LOCATORS: LocatorHealth[] = [
  {
    selector: "#checkout-btn",
    hit_count: 48,
    heal_count: 3,
    failure_count: 0,
    avg_confidence: 0.94,
    last_healed_to: "button[aria-label='Complete Checkout']",
  },
];

const INITIAL_APPROVALS: ApprovalItem[] = [
  {
    approval_id: "appr_demo_001",
    task_id: "task_demo_001",
    action_type: "high_risk_goal",
    target: "https://shop.example.com/checkout",
    risk_level: "high",
    reason: "Goal matched purchase safeguard policy.",
    status: "pending",
    reviewer: null,
    comment: "",
    created_at: "2026-01-01T00:00:03Z",
    decided_at: null,
  },
];

export interface AppProps {
  initialSessions?: BrowserSession[];
  initialTrace?: TraceStep[];
  initialLocators?: LocatorHealth[];
  initialWorkflows?: WorkflowRecord[];
  initialApprovals?: ApprovalItem[];
}

export const App: React.FC<AppProps> = ({
  initialSessions = INITIAL_SESSIONS,
  initialTrace = INITIAL_TRACE,
  initialLocators = INITIAL_LOCATORS,
  initialWorkflows = [],
  initialApprovals = INITIAL_APPROVALS,
}) => {
  const [activeTab, setActiveTab] = useState<TabId>("monitor");
  const [sessions] = useState<BrowserSession[]>(initialSessions);
  const [activeSessionId, setActiveSessionId] = useState<string | null>(
    initialSessions[0]?.session_id ?? null,
  );
  const [workflows, setWorkflows] = useState<WorkflowRecord[]>(initialWorkflows);
  const [approvals, setApprovals] = useState<ApprovalItem[]>(initialApprovals);

  const handleCreateWorkflow = (name: string, steps: WorkflowStep[]) => {
    const now = new Date().toISOString();
    const record: WorkflowRecord = {
      workflow_id: `wf_${workflows.length + 1}`,
      name,
      description: "",
      steps,
      tags: [],
      created_at: now,
      updated_at: now,
    };
    setWorkflows((prev) => [...prev, record]);
  };

  const handleDecideApproval = (approvalId: string, decision: "approved" | "rejected") => {
    const now = new Date().toISOString();
    setApprovals((prev) =>
      prev.map((item) =>
        item.approval_id === approvalId
          ? { ...item, status: decision, reviewer: "operator", decided_at: now }
          : item,
      ),
    );
  };

  const pendingCount = approvals.filter((a) => a.status === "pending").length;

  return (
    <div className="aiba-app">
      <header className="app-header">
        <h1>AIBA Operator Console</h1>
        <nav aria-label="Primary navigation">
          <button type="button" onClick={() => setActiveTab("monitor")}>
            Live Monitor
          </button>
          <button type="button" onClick={() => setActiveTab("workflows")}>
            Workflows
          </button>
          <button type="button" onClick={() => setActiveTab("locators")}>
            Locators
          </button>
          <button type="button" onClick={() => setActiveTab("approvals")}>
            Approvals ({pendingCount})
          </button>
        </nav>
      </header>

      <main className="app-main">
        {activeTab === "monitor" && (
          <>
            <LiveMonitor
              sessions={sessions}
              activeSessionId={activeSessionId}
              onSelectSession={setActiveSessionId}
            />
            <TraceTimeline taskId="task_demo_001" steps={initialTrace} />
          </>
        )}
        {activeTab === "workflows" && (
          <WorkflowBuilder workflows={workflows} onCreateWorkflow={handleCreateWorkflow} />
        )}
        {activeTab === "locators" && <LocatorInspector locators={initialLocators} />}
        {activeTab === "approvals" && (
          <ApprovalQueue approvals={approvals} onDecide={handleDecideApproval} />
        )}
      </main>
    </div>
  );
};

export default App;
