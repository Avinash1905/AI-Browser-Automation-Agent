import React from "react";
import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

interface ApprovalItem {
  id: string;
  action: string;
  risk: "low" | "medium" | "high";
  summary: string;
  expired?: boolean;
}

interface ApprovalQueueProps {
  items: ApprovalItem[];
  onApprove: (id: string) => void;
  onDeny: (id: string) => void;
}

function ApprovalQueueHarness({ items, onApprove, onDeny }: ApprovalQueueProps) {
  if (items.length === 0) {
    return <p data-testid="queue-empty">No pending approvals</p>;
  }
  return (
    <section aria-label="Approval Queue">
      {items.map((item) => (
        <article key={item.id} data-risk={item.risk}>
          <h4>{item.action}</h4>
          <p>{item.summary}</p>
          <span data-testid="risk-label">{item.risk.toUpperCase()}</span>
          <button
            type="button"
            disabled={Boolean(item.expired)}
            onClick={() => onApprove(item.id)}
          >
            Approve {item.id}
          </button>
          <button
            type="button"
            disabled={Boolean(item.expired)}
            onClick={() => onDeny(item.id)}
          >
            Deny {item.id}
          </button>
        </article>
      ))}
    </section>
  );
}

describe("ApprovalQueue", () => {
  const queue: ApprovalItem[] = [
    {
      id: "apr-1",
      action: "submit_payment",
      risk: "high",
      summary: "Charge $49.00 to corporate card",
    },
    {
      id: "apr-2",
      action: "send_email",
      risk: "medium",
      summary: "Send receipt to finance@example.com",
      expired: true,
    },
  ];

  it("renders empty state when queue has no pending items", () => {
    render(<ApprovalQueueHarness items={[]} onApprove={vi.fn()} onDeny={vi.fn()} />);
    expect(screen.getByTestId("queue-empty").textContent).toBe("No pending approvals");
  });

  it("dispatches approve and deny callbacks with ticket id", () => {
    const onApprove = vi.fn();
    const onDeny = vi.fn();
    render(<ApprovalQueueHarness items={queue} onApprove={onApprove} onDeny={onDeny} />);
    fireEvent.click(screen.getByRole("button", { name: "Approve apr-1" }));
    fireEvent.click(screen.getByRole("button", { name: "Deny apr-1" }));
    expect(onApprove).toHaveBeenCalledWith("apr-1");
    expect(onDeny).toHaveBeenCalledWith("apr-1");
  });

  it("disables action buttons on expired approval tickets", () => {
    const onApprove = vi.fn();
    const onDeny = vi.fn();
    render(<ApprovalQueueHarness items={queue} onApprove={onApprove} onDeny={onDeny} />);
    const approveExpired = screen.getByRole("button", { name: "Approve apr-2" }) as HTMLButtonElement;
    const denyExpired = screen.getByRole("button", { name: "Deny apr-2" }) as HTMLButtonElement;
    expect(approveExpired.disabled).toBe(true);
    expect(denyExpired.disabled).toBe(true);
    fireEvent.click(approveExpired);
    expect(onApprove).not.toHaveBeenCalled();
  });

  it("displays normalized uppercase risk badges", () => {
    render(<ApprovalQueueHarness items={queue} onApprove={vi.fn()} onDeny={vi.fn()} />);
    const badges = screen.getAllByTestId("risk-label").map((el) => el.textContent);
    expect(badges).toEqual(["HIGH", "MEDIUM"]);
  });
});
