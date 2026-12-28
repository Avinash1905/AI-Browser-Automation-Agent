export type SessionStatus = "ready" | "busy" | "closed" | "failed";
export type TaskStatus =
  | "pending"
  | "running"
  | "awaiting_approval"
  | "succeeded"
  | "failed"
  | "cancelled";

export interface BrowserSession {
  session_id: string;
  status: SessionStatus;
  browser_type: "chromium" | "firefox" | "webkit";
  headless: boolean;
  viewport_width: number;
  viewport_height: number;
  current_url: string | null;
  title: string;
  created_at: string;
  updated_at: string;
}

export interface TaskRecord {
  task_id: string;
  goal: string;
  session_id: string | null;
  start_url: string | null;
  status: TaskStatus;
  max_steps: number;
  step_count: number;
  requires_approval: boolean;
  error: string | null;
  created_at: string;
  updated_at: string;
}

export interface TraceStep {
  step_index: number;
  action_type: string;
  target: string | null;
  status: "pending" | "running" | "succeeded" | "failed";
  duration_ms: number;
  healed: boolean;
  error: string | null;
  timestamp: string;
}

export interface LocatorHealth {
  selector: string;
  hit_count: number;
  heal_count: number;
  failure_count: number;
  avg_confidence: number;
  last_healed_to: string | null;
}

export interface WorkflowStep {
  name: string;
  action_type: string;
  target?: string;
  value?: string;
  timeout_ms?: number;
  continue_on_error?: boolean;
}

export interface WorkflowRecord {
  workflow_id: string;
  name: string;
  description: string;
  steps: WorkflowStep[];
  tags: string[];
  created_at: string;
  updated_at: string;
}

export interface ApprovalItem {
  approval_id: string;
  task_id: string;
  action_type: string;
  target: string | null;
  risk_level: "low" | "medium" | "high" | "critical";
  reason: string;
  status: "pending" | "approved" | "rejected";
  reviewer: string | null;
  comment: string;
  created_at: string;
  decided_at: string | null;
}

export interface ListEnvelope<T> {
  items: T[];
  total: number;
}
