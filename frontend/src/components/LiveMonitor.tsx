import React from "react";
import type { BrowserSession } from "../types";

export interface LiveMonitorProps {
  sessions: BrowserSession[];
  activeSessionId: string | null;
  onSelectSession: (sessionId: string) => void;
  onLaunchSession?: () => void;
}

export const LiveMonitor: React.FC<LiveMonitorProps> = ({
  sessions,
  activeSessionId,
  onSelectSession,
  onLaunchSession,
}) => {
  const active = sessions.find((s) => s.session_id === activeSessionId) ?? sessions[0] ?? null;

  return (
    <section aria-label="Live browser monitor" className="panel">
      <header className="panel-header">
        <h2>Live Monitor</h2>
        {onLaunchSession && (
          <button type="button" onClick={onLaunchSession}>
            New Session
          </button>
        )}
      </header>

      {sessions.length === 0 ? (
        <p className="empty-state">No active browser sessions.</p>
      ) : (
        <>
          <ul className="session-list">
            {sessions.map((session) => (
              <li key={session.session_id}>
                <button
                  type="button"
                  aria-pressed={active?.session_id === session.session_id}
                  onClick={() => onSelectSession(session.session_id)}
                >
                  <span>{session.session_id}</span>
                  <span>{session.browser_type}</span>
                  <span data-status={session.status}>{session.status}</span>
                </button>
              </li>
            ))}
          </ul>

          {active && (
            <div className="viewport-preview" data-testid="active-session-detail">
              <p>
                <strong>URL:</strong> {active.current_url ?? "about:blank"}
              </p>
              <p>
                <strong>Viewport:</strong> {active.viewport_width}x{active.viewport_height} (
                {active.headless ? "headless" : "headed"})
              </p>
            </div>
          )}
        </>
      )}
    </section>
  );
};
