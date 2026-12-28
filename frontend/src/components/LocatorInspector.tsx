import React, { useState } from "react";
import type { LocatorHealth } from "../types";

export interface LocatorInspectorProps {
  locators: LocatorHealth[];
}

export const LocatorInspector: React.FC<LocatorInspectorProps> = ({ locators }) => {
  const [query, setQuery] = useState("");
  const filtered = locators.filter(
    (item) =>
      item.selector.toLowerCase().includes(query.toLowerCase()) ||
      (item.last_healed_to ?? "").toLowerCase().includes(query.toLowerCase()),
  );

  return (
    <section aria-label="Locator inspector" className="panel">
      <header className="panel-header">
        <h2>Locator Inspector</h2>
        <input
          type="search"
          aria-label="Filter locators"
          placeholder="Filter selectors..."
          value={query}
          onChange={(e) => setQuery(e.target.value)}
        />
      </header>

      {filtered.length === 0 ? (
        <p className="empty-state">No locators match the current filter.</p>
      ) : (
        <table>
          <thead>
            <tr>
              <th>Selector</th>
              <th>Hits</th>
              <th>Heals</th>
              <th>Failures</th>
              <th>Confidence</th>
              <th>Last Healed Target</th>
            </tr>
          </thead>
          <tbody>
            {filtered.map((item) => (
              <tr key={item.selector}>
                <td>
                  <code>{item.selector}</code>
                </td>
                <td>{item.hit_count}</td>
                <td>{item.heal_count}</td>
                <td>{item.failure_count}</td>
                <td>{(item.avg_confidence * 100).toFixed(0)}%</td>
                <td>{item.last_healed_to ? <code>{item.last_healed_to}</code> : "—"}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </section>
  );
};
