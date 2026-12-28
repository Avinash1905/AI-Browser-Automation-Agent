import type {
  ApprovalItem,
  BrowserSession,
  ListEnvelope,
  LocatorHealth,
  TaskRecord,
  TraceStep,
  WorkflowRecord,
  WorkflowStep,
} from "./types";

const DEFAULT_BASE_URL = "/api/v1";

async function requestJson<T>(url: string, init?: RequestInit): Promise<T> {
  const response = await fetch(url, {
    ...init,
    headers: {
      Accept: "application/json",
      "Content-Type": "application/json",
      ...(init?.headers ?? {}),
    },
  });
  if (!response.ok) {
    const body = await response.text();
    throw new Error(`API ${response.status}: ${body || response.statusText}`);
  }
  return (await response.json()) as T;
}

export function createAibaApi(baseUrl: string = DEFAULT_BASE_URL) {
  const root = baseUrl.replace(/\/$/, "");
  return {
    listSessions: () => requestJson<ListEnvelope<BrowserSession>>(`${root}/sessions`),
    createSession: (payload: {
      browser_type?: "chromium" | "firefox" | "webkit";
      headless?: boolean;
      start_url?: string;
    }) =>
      requestJson<BrowserSession>(`${root}/sessions`, {
        method: "POST",
        body: JSON.stringify(payload),
      }),
    listTasks: () => requestJson<ListEnvelope<TaskRecord>>(`${root}/tasks`),
    createTask: (payload: { goal: string; session_id?: string; start_url?: string }) =>
      requestJson<TaskRecord>(`${root}/tasks`, {
        method: "POST",
        body: JSON.stringify(payload),
      }),
    getTaskTrace: (taskId: string) =>
      requestJson<ListEnvelope<TraceStep> & { task_id: string }>(`${root}/tasks/${taskId}/trace`),
    listLocators: () => requestJson<ListEnvelope<LocatorHealth>>(`${root}/locators/health`),
    listWorkflows: () => requestJson<ListEnvelope<WorkflowRecord>>(`${root}/workflows`),
    createWorkflow: (payload: { name: string; description?: string; steps: WorkflowStep[] }) =>
      requestJson<WorkflowRecord>(`${root}/workflows`, {
        method: "POST",
        body: JSON.stringify(payload),
      }),
    runWorkflow: (workflowId: string, dryRun = true) =>
      requestJson<{ run_id: string; status: string }>(`${root}/workflows/${workflowId}/run`, {
        method: "POST",
        body: JSON.stringify({ dry_run: dryRun }),
      }),
    listApprovals: (status?: "pending" | "approved" | "rejected") =>
      requestJson<ListEnvelope<ApprovalItem>>(
        status ? `${root}/approvals?status=${encodeURIComponent(status)}` : `${root}/approvals`,
      ),
    decideApproval: (
      approvalId: string,
      decision: "approved" | "rejected",
      reviewer = "operator",
      comment = "",
    ) =>
      requestJson<ApprovalItem>(`${root}/approvals/${approvalId}/decision`, {
        method: "POST",
        body: JSON.stringify({ decision, reviewer, comment }),
      }),
  };
}

export const aibaApi = createAibaApi();
