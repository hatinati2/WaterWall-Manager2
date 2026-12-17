import { FormEvent, useCallback, useEffect, useMemo, useState } from "react";

const PANEL_BASE_PATH = window.location.pathname.replace(/\/+$/, "");
const API_BASE = `${PANEL_BASE_PATH}/api`;

type ApiIssue = {
  field: string;
  code: string;
  message: string;
};

type ConfigArtifact = {
  file_name: string;
  config: Record<string, unknown>;
};

type BuildResult = {
  ok: boolean;
  request_id?: string;
  recipe?: { id: string; version: string; title: string };
  configs?: {
    client: ConfigArtifact;
    server: ConfigArtifact;
  } | null;
  errors?: ApiIssue[];
  warnings?: string[];
  pair_manifest?: Array<Record<string, string>>;
};

type LogEvent = {
  event_id: string;
  occurred_at: string;
  level: "DEBUG" | "INFO" | "WARNING" | "ERROR" | "CRITICAL";
  component: string;
  event_code: string;
  message: string;
  request_id: string;
  recipe_id?: string;
  stage?: string;
  error_code?: string;
  exception_type?: string;
  duration_ms?: number;
};

type DiagnosticBundle = {
  schema_version: string;
  application: string;
  generated_at: string;
  event_count: number;
  events: LogEvent[];
  privacy: {
    includes_raw_configuration: boolean;
    includes_credentials_or_private_keys: boolean;
    includes_server_addresses: boolean;
    includes_exception_messages: boolean;
    note: string;
  };
};

type CoreStatus = {
  installed: boolean;
  version?: string;
  release?: string;
  architecture?: string;
  checksum_verified?: boolean;
  runtime_state: string;
};

type AuthStatus = {
  configured: boolean;
  authenticated: boolean;
  development_bypass?: boolean;
  csrf_token?: string | null;
};

type Tab = "wizard" | "logs";

function downloadJson(fileName: string, value: unknown) {
  const blob = new Blob([JSON.stringify(value, null, 2)], {
    type: "application/json",
  });
  const url = URL.createObjectURL(blob);
  const anchor = document.createElement("a");
  anchor.href = url;
  anchor.download = fileName;
  document.body.appendChild(anchor);
  anchor.click();
  anchor.remove();
  URL.revokeObjectURL(url);
}

function formatDate(value: string) {
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? value : date.toLocaleString();
}

function App() {
  const [tab, setTab] = useState<Tab>("wizard");
  const [localPort, setLocalPort] = useState("1080");
  const [serverAddress, setServerAddress] = useState("");
  const [serverPort, setServerPort] = useState("9443");
  const [destinationAddress, setDestinationAddress] = useState("127.0.0.1");
  const [destinationPort, setDestinationPort] = useState("22");
  const [building, setBuilding] = useState(false);
  const [result, setResult] = useState<BuildResult | null>(null);
  const [connectionError, setConnectionError] = useState("");
  const [authStatus, setAuthStatus] = useState<AuthStatus | null>(null);
  const [authChecking, setAuthChecking] = useState(true);
  const [authMessage, setAuthMessage] = useState("");
  const [csrfToken, setCsrfToken] = useState("");
  const [coreStatus, setCoreStatus] = useState<CoreStatus | null>(null);
  const [coreStatusError, setCoreStatusError] = useState("");
  const [coreStatusLoading, setCoreStatusLoading] = useState(false);

  useEffect(() => {
    let active = true;
    fetch(`${API_BASE}/auth/status`, { credentials: "same-origin", cache: "no-store" })
      .then(async (response) => {
        if (!response.ok) throw new Error("Authentication status is unavailable.");
        return (await response.json()) as AuthStatus;
      })
      .then((status) => {
        if (!active) return;
        setAuthStatus(status);
        setCsrfToken(status.csrf_token ?? "");
      })
      .catch(() => {
        if (!active) return;
        setAuthMessage("The panel API is unavailable. Check the service and panel URL.");
      })
      .finally(() => {
        if (active) setAuthChecking(false);
      });
    return () => { active = false; };
  }, []);

  useEffect(() => {
    if (!authStatus?.authenticated) {
      setCoreStatus(null);
      setCoreStatusError("");
      setCoreStatusLoading(false);
      return;
    }
    let active = true;
    setCoreStatusLoading(true);
    fetch(`${API_BASE}/core/status`, { credentials: "same-origin", cache: "no-store" })
      .then(async (response) => {
        if (!response.ok) throw new Error("Core status is unavailable.");
        return (await response.json()) as CoreStatus;
      })
      .then((status) => {
        if (active) setCoreStatus(status);
      })
      .catch(() => {
        if (active) setCoreStatusError("Could not read the local Core installation status.");
      })
      .finally(() => {
        if (active) setCoreStatusLoading(false);
      });
    return () => { active = false; };
  }, [authStatus?.authenticated]);

  const login = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const form = event.currentTarget;
    const data = new FormData(form);
    setAuthMessage("");
    try {
      const response = await fetch(`${API_BASE}/auth/login`, {
        method: "POST",
        credentials: "same-origin",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          username: String(data.get("username") ?? ""),
          password: String(data.get("password") ?? ""),
        }),
        cache: "no-store",
      });
      const payload = await response.json();
      if (!response.ok) {
        setAuthMessage(payload.detail ?? "Sign-in failed.");
        return;
      }
      setCsrfToken(payload.csrf_token ?? "");
      setAuthStatus((current) => current ? { ...current, configured: true, authenticated: true } : {
        configured: true, authenticated: true,
      });
      form.reset();
    } catch {
      setAuthMessage("Could not reach the authentication service.");
    }
  };

  const logout = async () => {
    try {
      await fetch(`${API_BASE}/auth/logout`, {
        method: "POST",
        credentials: "same-origin",
        headers: { "X-CSRF-Token": csrfToken },
        cache: "no-store",
      });
    } finally {
      setAuthStatus((current) => current ? { ...current, authenticated: false } : current);
      setCsrfToken("");
    }
  };

  const buildTunnel = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setBuilding(true);
    setResult(null);
    setConnectionError("");

    const payload = {
      local_port: Number(localPort),
      server_address: serverAddress.trim(),
      server_port: Number(serverPort),
      destination_address: destinationAddress.trim(),
      destination_port: Number(destinationPort),
    };

    try {
      const response = await fetch(
        `${API_BASE}/recipes/tcp.encrypted-forward/build`,
        {
          method: "POST",
          headers: {
            "Content-Type": "application/json",
            ...(csrfToken ? { "X-CSRF-Token": csrfToken } : {}),
          },
          body: JSON.stringify(payload),
          cache: "no-store",
        },
      );
      const data = (await response.json()) as BuildResult;
      setResult(data);
      if (!response.ok && !data.errors?.length) {
        setConnectionError("The build request failed. Check Logs & Diagnostics.");
      }
    } catch {
      setConnectionError(
        "Could not reach the Manager 2 API. Check the service and try again.",
      );
    } finally {
      setBuilding(false);
    }
  };

  const clearGeneratedConfigs = () => setResult(null);

  if (authChecking) {
    return (
      <main className="auth-shell">
        <div className="auth-card">
          <span className="brand-mark">W</span>
          <h1>WaterWall Manager 2</h1>
          <p>Checking panel access...</p>
        </div>
      </main>
    );
  }

  if (!authStatus || !authStatus.authenticated) {
    return (
      <main className="auth-shell">
        <form className="auth-card" onSubmit={login}>
          <span className="brand-mark">W</span>
          <p className="eyebrow">ADMIN ACCESS</p>
          <h1>Sign in to WaterWall Manager 2</h1>
          <p className="muted">Use the administrator credentials created during installation.</p>
          {!authStatus?.configured && (
            <div className="alert error-alert">
              <strong>Panel authentication is not provisioned</strong>
              <span>Complete the Manager 2 setup before enabling remote access.</span>
            </div>
          )}
          <label className="field">
            <span>Username</span>
            <input name="username" autoComplete="username" required disabled={!authStatus?.configured} />
          </label>
          <label className="field">
            <span>Password</span>
            <input name="password" type="password" autoComplete="current-password" required disabled={!authStatus?.configured} />
          </label>
          {authMessage && <div className="alert error-alert" role="alert">{authMessage}</div>}
          <button className="primary-button auth-submit" type="submit" disabled={!authStatus?.configured}>
            Sign in
          </button>
          <p className="http-warning">
            This panel uses HTTP. Restrict its port to trusted source IPs at the server and provider firewalls.
          </p>
        </form>
      </main>
    );
  }

  return (
    <main className="app-shell">
      <header className="topbar">
        <a className="brand" href="#" onClick={() => setTab("wizard")}>
          <span className="brand-mark">W</span>
          <span>
            <strong>WaterWall Manager 2</strong>
            <small>Simple tunnel management</small>
          </span>
        </a>
        <div className="topbar-meta">
          <span className="status-dot" />
          HTTP panel
          <span className="version-pill">Preview 0.2.0</span>
          {authStatus.configured && (
            <button type="button" className="sign-out-button" onClick={() => void logout()}>Sign out</button>
          )}
        </div>
      </header>

      <section className="welcome">
        <p className="eyebrow">WATERWALL MANAGER</p>
        <h1>What would you like to do?</h1>
        <p className="welcome-copy">
          Build a tunnel from your goal. Manager 2 generates both endpoint
          configurations and checks that they match.
        </p>
      </section>

      <section className="core-status-card" aria-label="Local WaterWall Core status">
        <div className="core-status-copy">
          <p className="eyebrow">LOCAL RUNTIME</p>
          <h2>WaterWall Core</h2>
          <p className="muted">
            {coreStatusError
              ? coreStatusError
              : coreStatusLoading
                ? "Checking the locally installed Core release..."
                : coreStatus?.installed
                  ? "The official Core binary was installed and checksum-verified with Manager 2. Tunnel activation from this preview is not available yet."
                  : "The official Core installation was not detected. Re-run the Manager 2 installer to provision it."}
          </p>
        </div>
        <div className="core-status-meta">
          <span className={coreStatus?.installed ? "core-status-pill installed" : "core-status-pill"}>
            {coreStatusError
              ? "Status unavailable"
              : coreStatusLoading
                ? "Checking..."
                : coreStatus?.installed
                  ? `Installed · ${coreStatus.release ?? coreStatus.version}`
                  : "Not detected"}
          </span>
          {coreStatus?.installed && (
            <small>{coreStatus.architecture} · SHA-256 verified</small>
          )}
        </div>
      </section>

      <nav className="tabs" aria-label="Main navigation">
        <button
          className={tab === "wizard" ? "tab active" : "tab"}
          onClick={() => setTab("wizard")}
          type="button"
        >
          <span aria-hidden="true">＋</span> New Tunnel
        </button>
        <button
          className={tab === "logs" ? "tab active" : "tab"}
          onClick={() => setTab("logs")}
          type="button"
        >
          <span aria-hidden="true">▤</span> Logs &amp; Diagnostics
        </button>
      </nav>

      {tab === "wizard" ? (
        <section className="panel-card">
          <div className="section-heading">
            <div>
              <p className="eyebrow">AVAILABLE RECIPE</p>
              <h2>Forward a TCP service through another server</h2>
              <p className="muted">
                Encrypted TCP forwarding · Recipe 1.0.0
              </p>
            </div>
            <span className="recipe-icon" aria-hidden="true">⇄</span>
          </div>

          <div className="flow-preview" aria-label="Tunnel flow">
            <div className="flow-node">
              <strong>Server A</strong>
              <span>Local application</span>
            </div>
            <span className="flow-arrow" aria-hidden="true">→</span>
            <div className="flow-node highlight">
              <strong>Encrypted tunnel</strong>
              <span>WaterWall Core</span>
            </div>
            <span className="flow-arrow" aria-hidden="true">→</span>
            <div className="flow-node">
              <strong>Server B</strong>
              <span>Final service</span>
            </div>
          </div>

          <form onSubmit={buildTunnel} className="wizard-form">
            <div className="form-section-title">
              <span className="step-number">1</span>
              <div>
                <h3>Where should the tunnel connect?</h3>
                <p>Enter the destination server and the service it can reach.</p>
              </div>
            </div>
            <div className="field-grid">
              <label className="field">
                <span>Destination server address</span>
                <input
                  autoComplete="off"
                  placeholder="203.0.113.10 or tunnel.example.com"
                  value={serverAddress}
                  onChange={(event) => setServerAddress(event.target.value)}
                  required
                />
                <small>Public IP address or hostname of Server B.</small>
              </label>
              <label className="field">
                <span>WaterWall listener port</span>
                <input
                  inputMode="numeric"
                  type="number"
                  min="1"
                  max="65535"
                  value={serverPort}
                  onChange={(event) => setServerPort(event.target.value)}
                  required
                />
                <small>Must be reachable from Server A.</small>
              </label>
              <label className="field">
                <span>Final service address</span>
                <input
                  autoComplete="off"
                  value={destinationAddress}
                  onChange={(event) => setDestinationAddress(event.target.value)}
                  required
                />
                <small>Address as seen from Server B, often 127.0.0.1.</small>
              </label>
              <label className="field">
                <span>Final service port</span>
                <input
                  inputMode="numeric"
                  type="number"
                  min="1"
                  max="65535"
                  value={destinationPort}
                  onChange={(event) => setDestinationPort(event.target.value)}
                  required
                />
                <small>For example, 22 for SSH or 443 for HTTPS.</small>
              </label>
            </div>

            <div className="form-section-title local-section">
              <span className="step-number">2</span>
              <div>
                <h3>Where will your local application connect?</h3>
                <p>Manager 2 binds this listener to 127.0.0.1 by default.</p>
              </div>
            </div>
            <label className="field compact-field">
              <span>Local application port</span>
              <input
                inputMode="numeric"
                type="number"
                min="1"
                max="65535"
                value={localPort}
                onChange={(event) => setLocalPort(event.target.value)}
                required
              />
              <small>Your application will connect to 127.0.0.1:{localPort || "1080"}.</small>
            </label>

            <div className="form-actions">
              <button className="primary-button" type="submit" disabled={building}>
                {building ? "Generating configurations..." : "Generate Client & Server Configs"}
              </button>
              <span className="muted small-copy">
                No server is contacted or changed.
              </span>
            </div>
          </form>

          {connectionError && (
            <div className="alert error-alert" role="alert">
              <strong>API connection problem</strong>
              <span>{connectionError}</span>
              <button type="button" className="inline-link" onClick={() => setTab("logs")}>
                Open Logs &amp; Diagnostics
              </button>
            </div>
          )}

          {result && (
            <section className={result.ok ? "result-card success-result" : "result-card error-result"}>
              <div className="result-heading">
                <div>
                  <p className="eyebrow">{result.ok ? "CONFIGURATION READY" : "BUILD NEEDS ATTENTION"}</p>
                  <h3>{result.ok ? "Your tunnel pair is ready" : "We could not build this tunnel"}</h3>
                  {result.request_id && (
                    <p className="muted small-copy">Request ID: <code>{result.request_id}</code></p>
                  )}
                </div>
                <span className={result.ok ? "result-status good" : "result-status bad"}>
                  {result.ok ? "Validated" : "Not generated"}
                </span>
              </div>

              {result.errors?.map((issue, index) => (
                <div className="issue-row" key={`${issue.field}-${index}`}>
                  <strong>{issue.field}</strong>
                  <span>{issue.message}</span>
                </div>
              ))}

              {result.ok && result.configs && (
                <>
                  <div className="download-grid">
                    <button
                      className="download-card"
                      type="button"
                      onClick={() => downloadJson(result.configs!.client.file_name, result.configs!.client.config)}
                    >
                      <span className="download-symbol">↓</span>
                      <strong>Client Configuration</strong>
                      <small>{result.configs.client.file_name}</small>
                    </button>
                    <button
                      className="download-card"
                      type="button"
                      onClick={() => downloadJson(result.configs!.server.file_name, result.configs!.server.config)}
                    >
                      <span className="download-symbol">↓</span>
                      <strong>Server Configuration</strong>
                      <small>{result.configs.server.file_name}</small>
                    </button>
                  </div>
                  <div className="alert warning-alert">
                    <strong>Keep these files private</strong>
                    <span>
                      Both configurations contain the same shared secret. Store and transfer them securely.
                      The generated password is held only in this browser session and is not saved by the panel.
                    </span>
                  </div>
                  {result.warnings?.map((warning, index) => (
                    <p className="warning-line" key={index}>{warning}</p>
                  ))}
                  <button type="button" className="text-button" onClick={clearGeneratedConfigs}>
                    Clear generated configurations from this page
                  </button>
                </>
              )}
            </section>
          )}
        </section>
      ) : (
        <LogsPanel />
      )}

      <footer className="footer">
        <span>WaterWall Manager 2 · Preview 0.2.0</span>
        <span>Direct IP panel · English UI</span>
      </footer>
    </main>
  );
}

function LogsPanel() {
  const [events, setEvents] = useState<LogEvent[]>([]);
  const [level, setLevel] = useState("ALL");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [shareMessage, setShareMessage] = useState("");

  const refresh = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const params = new URLSearchParams({ limit: "200" });
      if (level !== "ALL") params.set("level", level);
      const response = await fetch(`${API_BASE}/logs?${params}`, { cache: "no-store" });
      if (!response.ok) throw new Error("Log request failed.");
      const data = (await response.json()) as { events: LogEvent[] };
      setEvents(data.events);
    } catch {
      setError("Could not load diagnostic events. Check that the panel service is running.");
    } finally {
      setLoading(false);
    }
  }, [level]);

  useEffect(() => {
    void refresh();
  }, [refresh]);

  const loadBundle = async () => {
    const response = await fetch(`${API_BASE}/logs/export`, { cache: "no-store" });
    if (!response.ok) throw new Error("Report export failed.");
    return (await response.json()) as DiagnosticBundle;
  };

  const downloadReport = async () => {
    setShareMessage("");
    try {
      const report = await loadBundle();
      downloadJson("waterwall-manager2-diagnostics.json", report);
      setShareMessage("Sanitized report downloaded. Review it before sharing.");
    } catch {
      setError("Could not export the support report.");
    }
  };

  const copyReport = async () => {
    setShareMessage("");
    try {
      const report = await loadBundle();
      const reportText = JSON.stringify(report, null, 2);
      if (navigator.clipboard?.writeText) {
        await navigator.clipboard.writeText(reportText);
      } else {
        const temporary = document.createElement("textarea");
        temporary.value = reportText;
        temporary.setAttribute("readonly", "true");
        temporary.style.position = "fixed";
        temporary.style.opacity = "0";
        document.body.appendChild(temporary);
        temporary.select();
        const copied = document.execCommand("copy");
        temporary.remove();
        if (!copied) throw new Error("Clipboard access is unavailable.");
      }
      setShareMessage("Sanitized report copied. Paste it into your approved private support channel.");
    } catch {
      setError("Could not copy the report. Try downloading it instead.");
    }
  };

  const counts = useMemo(() => ({
    errors: events.filter((event) => event.level === "ERROR" || event.level === "CRITICAL").length,
    warnings: events.filter((event) => event.level === "WARNING").length,
  }), [events]);

  return (
    <section className="panel-card logs-panel">
      <div className="section-heading">
        <div>
          <p className="eyebrow">SUPPORT CENTER</p>
          <h2>Logs &amp; Diagnostics</h2>
          <p className="muted">
            Review recent events and export a privacy-safe report to help diagnose issues.
          </p>
        </div>
        <button className="secondary-button" type="button" onClick={() => void refresh()} disabled={loading}>
          {loading ? "Refreshing..." : "↻ Refresh"}
        </button>
      </div>

      <div className="log-stats">
        <div className="stat-card">
          <span className="stat-label">Visible events</span>
          <strong>{events.length}</strong>
        </div>
        <div className="stat-card">
          <span className="stat-label">Errors</span>
          <strong className={counts.errors ? "danger-text" : ""}>{counts.errors}</strong>
        </div>
        <div className="stat-card">
          <span className="stat-label">Warnings</span>
          <strong className={counts.warnings ? "warning-text" : ""}>{counts.warnings}</strong>
        </div>
      </div>

      <div className="logs-toolbar">
        <label className="filter-field">
          <span>Severity</span>
          <select value={level} onChange={(event) => setLevel(event.target.value)}>
            <option value="ALL">All levels</option>
            <option value="DEBUG">Debug</option>
            <option value="INFO">Info</option>
            <option value="WARNING">Warning</option>
            <option value="ERROR">Error</option>
            <option value="CRITICAL">Critical</option>
          </select>
        </label>
        <div className="report-actions">
          <button type="button" className="secondary-button" onClick={() => void copyReport()}>
            Copy Support Report
          </button>
          <button type="button" className="primary-button compact-button" onClick={() => void downloadReport()}>
            Download Report
          </button>
        </div>
      </div>

      {shareMessage && <div className="inline-success" role="status">{shareMessage}</div>}
      {error && <div className="alert error-alert" role="alert">{error}</div>}

      <div className="privacy-note">
        <strong>Privacy protection</strong>
        <span>
          Reports include registered events and safe diagnostic identifiers only. Raw configurations,
          passwords, private keys, server addresses and exception messages are excluded.
          Review the downloaded report before sharing it.
        </span>
      </div>

      <div className="retention-note">
        <span className="retention-dot" />
        Logs are held in memory in this preview and are cleared when the API restarts. Export a report before restarting.
      </div>

      <div className="table-wrap">
        <table className="log-table">
          <thead>
            <tr>
              <th>Time</th>
              <th>Severity</th>
              <th>Event</th>
              <th>Component</th>
              <th>Message</th>
              <th>Request ID</th>
            </tr>
          </thead>
          <tbody>
            {events.length === 0 ? (
              <tr>
                <td colSpan={6} className="empty-state">
                  {loading ? "Loading events..." : "No diagnostic events yet."}
                </td>
              </tr>
            ) : events.map((event) => (
              <tr key={event.event_id}>
                <td className="time-cell">{formatDate(event.occurred_at)}</td>
                <td><span className={`severity severity-${event.level.toLowerCase()}`}>{event.level}</span></td>
                <td><code>{event.event_code}</code>{event.error_code && <small className="sub-code">{event.error_code}</small>}</td>
                <td>{event.component}</td>
                <td>{event.message}{event.exception_type && <small className="sub-code">Exception type: {event.exception_type}</small>}</td>
                <td><code className="request-code">{event.request_id}</code></td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      <div className="logs-footer">
        <span>Showing up to 200 recent events · Maximum in-memory retention: 500</span>
        <span>Reports are exported only when you choose an action.</span>
      </div>
    </section>
  );
}

export default App;
