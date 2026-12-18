import { ChangeEvent, FormEvent, useCallback, useEffect, useMemo, useState } from "react";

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

type PeerPackage = {
  schema_version: number;
  recipe: { id: string; version: string };
  target_role: "client" | "server";
  configs: {
    client: Record<string, unknown>;
    server: Record<string, unknown>;
  };
};

type BuildResult = {
  ok: boolean;
  request_id?: string;
  local_role?: "client" | "server";
  peer_package?: PeerPackage;
  core?: CoreStatus;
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

type ModuleCatalogEntry = {
  id: string;
  title: string;
  category: string;
  status: "ready" | "integration_pending";
  summary: string;
  integration_note?: string | null;
};

type ManagedTunnel = {
  recipe_id: string;
  recipe_version: string;
  recipe_title: string;
  local_role: "client" | "server";
  applied_at: string;
  client_listen_address: string;
  local_port: number;
  server_listen_address: string;
  server_address: string;
  server_port: number;
  destination_address: string;
  destination_port: number;
};

type CoreStatus = {
  installed: boolean;
  version?: string;
  release?: string;
  architecture?: string;
  checksum_verified?: boolean;
  configured: boolean;
  runtime_state: string;
  service_state?: string;
  service_enabled?: boolean;
  role?: "client" | "server" | null;
  recipe_id?: string | null;
  peer_config_available?: boolean;
};

type AuthStatus = {
  configured: boolean;
  authenticated: boolean;
  development_bypass?: boolean;
  csrf_token?: string | null;
};

type PairingInvitation = {
  ok: boolean;
  code: string;
  manager_id: string;
  remote_role: "client" | "server";
  fingerprint: string;
  created_at: number;
  expires_at: number;
  endpoint: { host: string; port: number };
};

type PairingPreview = {
  ok: boolean;
  manager_id: string;
  fingerprint: string;
  remote_role: "client" | "server";
  expires_at: number;
  endpoint: { host: string; port: number };
};

type PairingPeer = {
  manager_id: string;
  fingerprint: string;
  local_role: "client" | "server";
  peer_role: "client" | "server";
  paired_at: number;
};

type Tab = "wizard" | "servers" | "logs";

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
  const [localPort, setLocalPort] = useState("");
  const [clientListenAddress, setClientListenAddress] = useState("");
  const [serverListenAddress, setServerListenAddress] = useState("");
  const [localRole, setLocalRole] = useState<"client" | "server">("client");
  const [serverAddress, setServerAddress] = useState("");
  const [serverPort, setServerPort] = useState("");
  const [destinationAddress, setDestinationAddress] = useState("");
  const [destinationPort, setDestinationPort] = useState("");
  const [selectedRecipeId, setSelectedRecipeId] = useState("tcp.encrypted-forward");
  const [moduleCatalog, setModuleCatalog] = useState<ModuleCatalogEntry[]>([]);
  const [moduleCatalogError, setModuleCatalogError] = useState("");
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
  const [coreBusy, setCoreBusy] = useState(false);
  const [importBusy, setImportBusy] = useState(false);
  const [coreActionError, setCoreActionError] = useState("");
  const [managedTunnel, setManagedTunnel] = useState<ManagedTunnel | null>(null);
  const [managedTunnelError, setManagedTunnelError] = useState("");
  const [managedTunnelNotice, setManagedTunnelNotice] = useState("");
  const [managedTunnelLoading, setManagedTunnelLoading] = useState(false);
  const [editingCurrentTunnel, setEditingCurrentTunnel] = useState(false);
  const [deleteConfirmationOpen, setDeleteConfirmationOpen] = useState(false);
  const [pairingPeers, setPairingPeers] = useState<PairingPeer[]>([]);
  const [pairingPeersLoading, setPairingPeersLoading] = useState(false);
  const [pairingHost, setPairingHost] = useState("");
  const [pairingRemoteRole, setPairingRemoteRole] = useState<"" | "client" | "server">("");
  const [pairingInvitation, setPairingInvitation] = useState<PairingInvitation | null>(null);
  const [pairingCode, setPairingCode] = useState("");
  const [pairingPreview, setPairingPreview] = useState<PairingPreview | null>(null);
  const [pairingExpectedFingerprint, setPairingExpectedFingerprint] = useState("");
  const [pairingBusy, setPairingBusy] = useState(false);
  const [pairingError, setPairingError] = useState("");
  const [pairingNotice, setPairingNotice] = useState("");

  const isUdpRecipe = selectedRecipeId === "udp.encrypted-forward";
  const isMuxRecipe = selectedRecipeId === "tcp.mux-encrypted-forward";
  const transportLabel = isUdpRecipe ? "UDP" : "TCP";
  const listenerNodeType = isUdpRecipe ? "UdpListener" : "TcpListener";
  const connectorNodeType = isUdpRecipe ? "UdpConnector" : "TcpConnector";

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

  const refreshCoreStatus = useCallback(async () => {
    setCoreStatusLoading(true);
    setCoreStatusError("");
    try {
      const response = await fetch(`${API_BASE}/core/status`, {
        credentials: "same-origin",
        cache: "no-store",
      });
      if (!response.ok) throw new Error("Core status is unavailable.");
      const status = (await response.json()) as CoreStatus;
      setCoreStatus(status);
      if (status.recipe_id === "tcp.encrypted-forward" || status.recipe_id === "tcp.mux-encrypted-forward") {
        setSelectedRecipeId(status.recipe_id);
      }
      return status;
    } catch {
      setCoreStatusError("Could not read the local Core installation status.");
      return null;
    } finally {
      setCoreStatusLoading(false);
    }
  }, []);

  useEffect(() => {
    if (!authStatus?.authenticated) {
      setCoreStatus(null);
      setCoreStatusError("");
      setCoreStatusLoading(false);
      return;
    }
    void refreshCoreStatus();
  }, [authStatus?.authenticated, refreshCoreStatus]);

  const refreshManagedTunnel = useCallback(async () => {
    setManagedTunnelLoading(true);
    setManagedTunnelError("");
    try {
      const response = await fetch(`${API_BASE}/core/managed-tunnel`, {
        credentials: "same-origin",
        cache: "no-store",
      });
      if (!response.ok) throw new Error("Managed tunnel details are unavailable.");
      const payload = (await response.json()) as {
        configured: boolean;
        tunnel: ManagedTunnel | null;
      };
      setManagedTunnel(payload.configured ? payload.tunnel : null);
      return payload.configured ? payload.tunnel : null;
    } catch {
      setManagedTunnelError("Could not load the tunnel managed by this panel.");
      return null;
    } finally {
      setManagedTunnelLoading(false);
    }
  }, []);

  useEffect(() => {
    if (!authStatus?.authenticated) {
      setManagedTunnel(null);
      setManagedTunnelError("");
      setManagedTunnelNotice("");
      return;
    }
    void refreshManagedTunnel();
  }, [authStatus?.authenticated, refreshManagedTunnel]);


  useEffect(() => {
    if (!editingCurrentTunnel || tab !== "wizard") return;
    document.getElementById("tunnel-form")?.scrollIntoView({
      behavior: "smooth",
      block: "start",
    });
  }, [editingCurrentTunnel, tab]);

  useEffect(() => {
    if (!authStatus?.authenticated) {
      setModuleCatalog([]);
      setModuleCatalogError("");
      return;
    }
    let cancelled = false;
    const loadModuleCatalog = async () => {
      try {
        const response = await fetch(`${API_BASE}/modules`, {
          credentials: "same-origin",
          cache: "no-store",
        });
        if (!response.ok) throw new Error("Module catalog is unavailable.");
        const payload = (await response.json()) as { modules?: ModuleCatalogEntry[] };
        if (!cancelled) {
          setModuleCatalog(Array.isArray(payload.modules) ? payload.modules : []);
          setModuleCatalogError("");
        }
      } catch {
        if (!cancelled) setModuleCatalogError("Could not load the module catalog.");
      }
    };
    void loadModuleCatalog();
    return () => {
      cancelled = true;
    };
  }, [authStatus?.authenticated]);

  const refreshPairingPeers = useCallback(async () => {
    setPairingPeersLoading(true);
    try {
      const response = await fetch(`${API_BASE}/pairing/peers`, {
        credentials: "same-origin",
        cache: "no-store",
      });
      if (!response.ok) throw new Error("Peer list is unavailable.");
      const payload = (await response.json()) as { peers?: PairingPeer[] };
      setPairingPeers(Array.isArray(payload.peers) ? payload.peers : []);
    } catch {
      setPairingError("Could not load paired server identities.");
    } finally {
      setPairingPeersLoading(false);
    }
  }, []);

  useEffect(() => {
    if (!authStatus?.authenticated) {
      setPairingPeers([]);
      setPairingError("");
      setPairingNotice("");
      return;
    }
    void refreshPairingPeers();
  }, [authStatus?.authenticated, refreshPairingPeers]);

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

  const createPairingInvitation = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setPairingBusy(true);
    setPairingError("");
    setPairingNotice("");
    setPairingInvitation(null);
    try {
      const response = await fetch(`${API_BASE}/pairing/invitations`, {
        method: "POST",
        credentials: "same-origin",
        headers: {
          "Content-Type": "application/json",
          ...(csrfToken ? { "X-CSRF-Token": csrfToken } : {}),
        },
        body: JSON.stringify({
          advertised_host: pairingHost.trim(),
          remote_role: pairingRemoteRole,
        }),
        cache: "no-store",
      });
      const payload = await response.json();
      if (!response.ok || !payload.ok) {
        setPairingError(payload.detail ?? "A connection invitation could not be created.");
        return;
      }
      setPairingInvitation(payload as PairingInvitation);
      setPairingNotice("Invitation created. It is valid for a short time and can be used once.");
    } catch {
      setPairingError("Could not reach the pairing service. Check the panel and try again.");
    } finally {
      setPairingBusy(false);
    }
  };

  const previewPairingCode = async () => {
    setPairingBusy(true);
    setPairingError("");
    setPairingNotice("");
    setPairingPreview(null);
    setPairingExpectedFingerprint("");
    try {
      const response = await fetch(`${API_BASE}/pairing/preview`, {
        method: "POST",
        credentials: "same-origin",
        headers: {
          "Content-Type": "application/json",
          ...(csrfToken ? { "X-CSRF-Token": csrfToken } : {}),
        },
        body: JSON.stringify({ code: pairingCode.trim() }),
        cache: "no-store",
      });
      const payload = await response.json();
      if (!response.ok || !payload.ok) {
        setPairingError(payload.detail ?? "The connection code is invalid or expired.");
        return;
      }
      setPairingPreview(payload as PairingPreview);
      setPairingNotice("Code verified. Confirm the fingerprint with the inviter through a separate trusted channel before connecting.");
    } catch {
      setPairingError("Could not validate the connection code. Check the panel and try again.");
    } finally {
      setPairingBusy(false);
    }
  };

  const connectPairedServer = async () => {
    if (!pairingPreview || pairingExpectedFingerprint.trim() !== pairingPreview.fingerprint) {
      setPairingError("Enter the exact fingerprint received separately from the inviter before connecting.");
      return;
    }
    setPairingBusy(true);
    setPairingError("");
    setPairingNotice("");
    try {
      const response = await fetch(`${API_BASE}/pairing/connect`, {
        method: "POST",
        credentials: "same-origin",
        headers: {
          "Content-Type": "application/json",
          ...(csrfToken ? { "X-CSRF-Token": csrfToken } : {}),
        },
        body: JSON.stringify({
          code: pairingCode.trim(),
          expected_fingerprint: pairingExpectedFingerprint.trim(),
        }),
        cache: "no-store",
      });
      const payload = await response.json();
      if (!response.ok || !payload.ok) {
        setPairingError(payload.detail ?? "The secure pairing exchange could not be completed.");
        return;
      }
      setPairingNotice("Server identities are now paired. This does not deploy or start a tunnel.");
      setPairingCode("");
      setPairingPreview(null);
      setPairingExpectedFingerprint("");
      await refreshPairingPeers();
    } catch {
      setPairingError("Could not connect to the invited Manager. Check the address and network path.");
    } finally {
      setPairingBusy(false);
    }
  };

  const forgetPairedServer = async (peer: PairingPeer) => {
    const confirmed = window.confirm(
      `Forget ${peer.manager_id} from this server only? The other Manager keeps its own peer record. This does not change any WaterWall tunnel.`,
    );
    if (!confirmed) return;
    setPairingBusy(true);
    setPairingError("");
    setPairingNotice("");
    try {
      const response = await fetch(
        `${API_BASE}/pairing/peers/${encodeURIComponent(peer.manager_id)}`,
        {
          method: "DELETE",
          credentials: "same-origin",
          headers: csrfToken ? { "X-CSRF-Token": csrfToken } : {},
          cache: "no-store",
        },
      );
      const payload = await response.json();
      if (!response.ok || !payload.ok) {
        setPairingError(payload.detail ?? "The paired server could not be forgotten on this installation.");
        return;
      }
      setPairingNotice("The peer identity was forgotten on this server only. Repeat on the other Manager if needed.");
      await refreshPairingPeers();
    } catch {
      setPairingError("Could not update the paired server list. Check the panel and try again.");
    } finally {
      setPairingBusy(false);
    }
  };

  const copyPairingInvitation = async () => {
    if (!pairingInvitation?.code) return;
    try {
      await navigator.clipboard.writeText(pairingInvitation.code);
      setPairingNotice("Invitation code copied. Transfer it only through a trusted private channel.");
      setPairingError("");
    } catch {
      setPairingNotice("Select and copy the invitation code manually. Transfer it only through a trusted private channel.");
    }
  };

  const buildTunnel = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setBuilding(true);
    setResult(null);
    setConnectionError("");
    setCoreActionError("");

    const payload = {
      recipe_id: selectedRecipeId,
      local_role: localRole,
      local_port: Number(localPort),
      client_listen_address: clientListenAddress.trim(),
      server_listen_address: serverListenAddress.trim(),
      server_address: serverAddress.trim(),
      server_port: Number(serverPort),
      destination_address: destinationAddress.trim(),
      destination_port: Number(destinationPort),
    };

    try {
      const response = await fetch(`${API_BASE}/core/apply`, {
        method: "POST",
        credentials: "same-origin",
        headers: {
          "Content-Type": "application/json",
          ...(csrfToken ? { "X-CSRF-Token": csrfToken } : {}),
        },
        body: JSON.stringify(payload),
        cache: "no-store",
      });
      const data = (await response.json()) as BuildResult;
      setResult(data);
      if (data.core) setCoreStatus(data.core);
      else if (!data.ok) await refreshCoreStatus();
      if (data.ok) {
        setEditingCurrentTunnel(false);
        setDeleteConfirmationOpen(false);
        setManagedTunnelNotice("Tunnel changes were saved on this server. Import the new partner package on the other server before testing the updated connection.");
        await refreshManagedTunnel();
      }
      if (!response.ok && !data.errors?.length) {
        setConnectionError("The Core setup request failed. Check Logs & Diagnostics.");
      }
    } catch {
      setConnectionError(
        "Could not reach the Manager 2 API. Check the service and try again.",
      );
    } finally {
      setBuilding(false);
    }
  };

  const editCurrentTunnel = () => {
    if (!managedTunnel) return;
    setLocalRole(managedTunnel.local_role);
    setSelectedRecipeId(managedTunnel.recipe_id);
    setLocalPort(String(managedTunnel.local_port));
    setClientListenAddress(managedTunnel.client_listen_address);
    setServerListenAddress(managedTunnel.server_listen_address);
    setServerAddress(managedTunnel.server_address);
    setServerPort(String(managedTunnel.server_port));
    setDestinationAddress(managedTunnel.destination_address);
    setDestinationPort(String(managedTunnel.destination_port));
    setEditingCurrentTunnel(true);
    setDeleteConfirmationOpen(false);
    setManagedTunnelNotice("");
    setResult(null);
    setConnectionError("");
    setTab("wizard");
  };

  const cancelCurrentTunnelEdit = () => {
    if (managedTunnel) {
      setLocalRole(managedTunnel.local_role);
      setSelectedRecipeId(managedTunnel.recipe_id);
      setLocalPort(String(managedTunnel.local_port));
      setClientListenAddress(managedTunnel.client_listen_address);
      setServerListenAddress(managedTunnel.server_listen_address);
      setServerAddress(managedTunnel.server_address);
      setServerPort(String(managedTunnel.server_port));
      setDestinationAddress(managedTunnel.destination_address);
      setDestinationPort(String(managedTunnel.destination_port));
    }
    setEditingCurrentTunnel(false);
    setResult(null);
    setConnectionError("");
  };

  const deleteCurrentTunnel = async () => {
    setCoreBusy(true);
    setCoreActionError("");
    setManagedTunnelNotice("");
    try {
      const response = await fetch(`${API_BASE}/core/delete`, {
        method: "POST",
        credentials: "same-origin",
        headers: {
          "Content-Type": "application/json",
          ...(csrfToken ? { "X-CSRF-Token": csrfToken } : {}),
        },
        body: JSON.stringify({}),
        cache: "no-store",
      });
      const payload = await response.json();
      if (!response.ok || !payload.ok) {
        setCoreActionError(payload.errors?.[0]?.message ?? "The local tunnel could not be removed.");
        await refreshCoreStatus();
        await refreshManagedTunnel();
        return;
      }

      setManagedTunnel(null);
      setManagedTunnelError("");
      setDeleteConfirmationOpen(false);
      setEditingCurrentTunnel(false);
      setCoreStatus(payload.core as CoreStatus);
      setManagedTunnelNotice("The tunnel configuration was removed from this server. The partner endpoint on the other server was not changed.");
      setResult(null);
      setConnectionError("");
      setLocalRole("client");
      setSelectedRecipeId("tcp.encrypted-forward");
      setLocalPort("");
      setClientListenAddress("");
      setServerListenAddress("");
      setServerAddress("");
      setServerPort("");
      setDestinationAddress("");
      setDestinationPort("");
    } catch {
      setCoreActionError("Could not reach the local tunnel management API.");
    } finally {
      setCoreBusy(false);
    }
  };

  const runCoreAction = async (action: "start" | "stop" | "restart") => {
    setCoreBusy(true);
    setCoreActionError("");
    try {
      const response = await fetch(`${API_BASE}/core/action`, {
        method: "POST",
        credentials: "same-origin",
        headers: {
          "Content-Type": "application/json",
          ...(csrfToken ? { "X-CSRF-Token": csrfToken } : {}),
        },
        body: JSON.stringify({ action }),
        cache: "no-store",
      });
      const payload = await response.json();
      if (!response.ok || !payload.ok) {
        setCoreActionError(payload.errors?.[0]?.message ?? "The Core service action failed.");
        await refreshCoreStatus();
        return;
      }
      setCoreStatus(payload.core as CoreStatus);
    } catch {
      setCoreActionError("Could not reach the local Core service controller.");
    } finally {
      setCoreBusy(false);
    }
  };

  const downloadPeerPackage = async () => {
    setCoreActionError("");
    try {
      const response = await fetch(`${API_BASE}/core/peer-package`, {
        credentials: "same-origin",
        cache: "no-store",
      });
      if (!response.ok) throw new Error("No partner package is available.");
      const packageData = (await response.json()) as PeerPackage;
      downloadJson("waterwall-manager2-partner-package.json", packageData);
    } catch {
      setCoreActionError("Could not download the partner configuration package.");
    }
  };

  const importPeerPackage = async (event: ChangeEvent<HTMLInputElement>) => {
    const file = event.target.files?.[0];
    event.target.value = "";
    if (!file) return;
    setImportBusy(true);
    setResult(null);
    setConnectionError("");
    setCoreActionError("");
    try {
      const parsed = JSON.parse(await file.text()) as PeerPackage;
      const response = await fetch(`${API_BASE}/core/import`, {
        method: "POST",
        credentials: "same-origin",
        headers: {
          "Content-Type": "application/json",
          ...(csrfToken ? { "X-CSRF-Token": csrfToken } : {}),
        },
        body: JSON.stringify({ package: parsed }),
        cache: "no-store",
      });
      const payload = await response.json();
      if (!response.ok || !payload.ok) {
        setConnectionError(payload.errors?.[0]?.message ?? "The partner package could not be imported.");
        return;
      }
      setResult({
        ok: true,
        request_id: payload.request_id,
        local_role: payload.local_role,
        peer_package: payload.peer_package as PeerPackage,
      });
      setCoreStatus(payload.core as CoreStatus);
      setEditingCurrentTunnel(false);
      setDeleteConfirmationOpen(false);
      setManagedTunnelNotice("The partner configuration was imported on this server.");
      await refreshManagedTunnel();
    } catch {
      setConnectionError("The selected file is not a valid Manager 2 partner package.");
    } finally {
      setImportBusy(false);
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
                ? "Checking the local Core service..."
                : !coreStatus?.installed
                  ? "The official Core installation was not detected. Re-run the Manager 2 installer."
                  : !coreStatus.configured
                    ? "The official Core binary is installed and verified. Choose this server's role and apply a tunnel configuration below."
                    : coreStatus.runtime_state === "active"
                      ? `Core is running on this server as the ${coreStatus.role === "client" ? "Client" : "Server"} endpoint.`
                      : coreStatus.runtime_state === "stopped"
                        ? "A local configuration is saved. Core is stopped; start it when you are ready."
                        : coreStatus.runtime_state === "failed"
                          ? "Core failed to start. Open Logs & Diagnostics and check the service state."
                          : "A local configuration is saved, but the Core service state is unavailable."}
          </p>
        </div>
        <div className="core-status-meta">
          <span className={coreStatus?.runtime_state === "active" ? "core-status-pill installed" : "core-status-pill"}>
            {coreStatusError
              ? "Status unavailable"
              : coreStatusLoading
                ? "Checking..."
                : !coreStatus?.installed
                  ? "Not detected"
                  : coreStatus.configured
                    ? coreStatus.runtime_state.replaceAll("_", " ")
                    : `Installed · ${coreStatus.release ?? coreStatus.version}`}
          </span>
          {coreStatus?.installed && (
            <small>{coreStatus.architecture} · SHA-256 verified</small>
          )}
          {coreStatus?.configured && (
            <small>Local role: {coreStatus.role === "client" ? "Client" : "Server"}</small>
          )}
        </div>
        {coreStatus?.configured && (
          <div className="core-control-actions">
            <button type="button" className="secondary-button" disabled={coreBusy || importBusy || coreStatus.runtime_state === "active"} onClick={() => void runCoreAction("start")}>
              Start
            </button>
            <button type="button" className="secondary-button" disabled={coreBusy || importBusy || (coreStatus.service_state !== "active" && !coreStatus.service_enabled)} onClick={() => void runCoreAction("stop")}>
              Stop
            </button>
            <button type="button" className="secondary-button" disabled={coreBusy || importBusy || coreStatus.runtime_state === "unavailable"} onClick={() => void runCoreAction("restart")}>
              Restart
            </button>
            {coreStatus.peer_config_available && (
              <button type="button" className="secondary-button" disabled={coreBusy || importBusy} onClick={() => void downloadPeerPackage()}>
                Download partner package
              </button>
            )}
          </div>
        )}
      </section>
      {managedTunnel && (
        <section className="tunnel-management-card" aria-label="Manage current tunnel">
          <div className="tunnel-management-heading">
            <div>
              <p className="eyebrow">TUNNEL MANAGEMENT</p>
              <h2>Current tunnel</h2>
              <p className="muted">{managedTunnel.recipe_title} · {managedTunnel.recipe_version}</p>
            </div>
            <span className={coreStatus?.runtime_state === "active" ? "core-status-pill installed" : "core-status-pill"}>
              {coreStatus?.runtime_state === "active" ? "Running" : coreStatus?.runtime_state ?? "Configured"}
            </span>
          </div>
          <div className="managed-tunnel-grid">
            <div><span>Local role</span><strong>{managedTunnel.local_role === "client" ? "Client" : "Server"}</strong></div>
            <div><span>Client entry</span><strong>{managedTunnel.client_listen_address}:{managedTunnel.local_port}</strong></div>
            <div><span>Server B listener</span><strong>{managedTunnel.server_listen_address}:{managedTunnel.server_port}</strong></div>
            <div><span>Remote WaterWall server</span><strong>{managedTunnel.server_address}:{managedTunnel.server_port}</strong></div>
            <div><span>Final service</span><strong>{managedTunnel.destination_address}:{managedTunnel.destination_port}</strong></div>
            <div><span>Applied</span><strong>{formatDate(managedTunnel.applied_at)}</strong></div>
          </div>
          {managedTunnelError && <p className="module-catalog-error" role="alert">{managedTunnelError}</p>}
          {managedTunnelNotice && <p className="managed-tunnel-notice" role="status">{managedTunnelNotice}</p>}
          <div className="tunnel-management-actions">
            <button type="button" className="secondary-button" disabled={coreBusy || importBusy || building || managedTunnelLoading} onClick={editCurrentTunnel}>
              Edit configuration
            </button>
            <button type="button" className="danger-button" disabled={coreBusy || importBusy || building} onClick={() => setDeleteConfirmationOpen((open) => !open)}>
              Remove tunnel from this server
            </button>
          </div>
          {deleteConfirmationOpen && (
            <div className="delete-confirmation" role="alert">
              <strong>Remove this tunnel configuration?</strong>
              <p>
                Core will be stopped and this panel's local tunnel files will be removed. The other server's partner endpoint will not be changed; remove it separately from that server's Manager 2 panel.
              </p>
              <div className="tunnel-management-actions">
                <button type="button" className="danger-button" disabled={coreBusy || importBusy} onClick={() => void deleteCurrentTunnel()}>
                  {coreBusy ? "Removing..." : "Confirm removal"}
                </button>
                <button type="button" className="secondary-button" disabled={coreBusy} onClick={() => setDeleteConfirmationOpen(false)}>
                  Cancel
                </button>
              </div>
            </div>
          )}
        </section>
      )}
      {!managedTunnel && managedTunnelNotice && (
        <p className="managed-tunnel-notice" role="status">{managedTunnelNotice}</p>
      )}
      {!managedTunnel && coreStatus?.configured && managedTunnelError && (
        <div className="alert error-alert" role="alert">{managedTunnelError}</div>
      )}
      {coreActionError && <div className="alert error-alert" role="alert">{coreActionError}</div>}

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
        <button
          className={tab === "servers" ? "tab active" : "tab"}
          onClick={() => setTab("servers")}
          type="button"
        >
          <span aria-hidden="true">⇄</span> Server Pairing
        </button>
      </nav>

      {tab === "wizard" ? (
        <section className="panel-card">
          <div className="section-heading">
            <div>
              <p className="eyebrow">AVAILABLE RECIPE</p>
              <h2>Forward a {transportLabel} service through another server</h2>
              <p className="muted">
                {isUdpRecipe
                  ? "Encrypted UDP forwarding · Recipe 1.0.0"
                  : isMuxRecipe
                    ? "Multiplexed encrypted TCP forwarding · Recipe 1.0.0"
                    : "Encrypted TCP forwarding · Recipe 1.1.0"}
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
              <strong>
                {isUdpRecipe
                  ? "Encrypted UDP"
                  : isMuxRecipe
                    ? "Mux + Encryption"
                    : "Encrypted TCP"}
              </strong>
              <span>WaterWall Core</span>
            </div>
            <span className="flow-arrow" aria-hidden="true">→</span>
            <div className="flow-node">
              <strong>Server B</strong>
              <span>Final service</span>
            </div>
          </div>

          <form id="tunnel-form" onSubmit={buildTunnel} className="wizard-form">
            {editingCurrentTunnel && (
              <div className="alert warning-alert" role="note">
                <strong>Editing the current tunnel</strong>
                <span>Review the values below and save your changes. The updated partner package contains a new matching configuration; import it on the other server before testing the changed tunnel.</span>
                <button type="button" className="secondary-button" onClick={cancelCurrentTunnelEdit}>
                  Cancel editing
                </button>
              </div>
            )}
            <div className="field role-field">
              <span>Which role does this server have?</span>
              <select value={localRole} onChange={(event) => setLocalRole(event.target.value as "client" | "server")}>
                <option value="client">Client — the server where your application connects</option>
                <option value="server">Server — the server that reaches the final service</option>
              </select>
              <small>Manager 2 applies only this side locally and prepares a partner package for the other server.</small>
            </div>
            <div className="field role-field">
              <span>Connection handling</span>
              <select
                value={selectedRecipeId}
                onChange={(event) => setSelectedRecipeId(event.target.value)}
                disabled={building}
              >
                <option value="tcp.encrypted-forward">Standard encrypted TCP forwarding</option>
                <option value="tcp.mux-encrypted-forward">Multiplex concurrent TCP connections (Mux)</option>
                <option value="udp.encrypted-forward">Encrypted UDP forwarding</option>
              </select>
              {isUdpRecipe ? (
                <small>
                  UDP carries separate datagrams. Delivery is best-effort: datagrams may be lost, duplicated, or arrive out of order. Both servers must use this same method.
                </small>
              ) : isMuxRecipe ? (
                <small>
                  Mux lets concurrent logical TCP connections share parent transport connections. Both servers must use the same selected method.
                </small>
              ) : (
                <small>
                  Encrypted TCP forwarding carries a byte stream between the two servers. Both servers must use the same selected method.
                </small>
              )}
            </div>
            <div className="module-catalog" aria-label="WaterWall module catalog">
              <div className="module-catalog-heading">
                <div>
                  <p className="eyebrow">MODULAR ENGINE</p>
                  <strong>Available building blocks</strong>
                </div>
                <span>Catalog</span>
              </div>
              {moduleCatalogError && <p className="module-catalog-error">{moduleCatalogError}</p>}
              <div className="module-catalog-grid">
                {moduleCatalog.map((module) => (
                  <article className="module-catalog-card" key={module.id}>
                    <div className="module-catalog-card-heading">
                      <strong>{module.title}</strong>
                      <span className={module.status === "ready" ? "module-status ready" : "module-status pending"}>
                        {module.status === "ready" ? "READY" : "INTEGRATION PENDING"}
                      </span>
                    </div>
                    <p>{module.summary}</p>
                    {module.integration_note && <small>{module.integration_note}</small>}
                  </article>
                ))}
              </div>
            </div>
            <div className="form-section-title">
              <span className="step-number">1</span>
              <div>
                <h3>Client / remote-transport — {connectorNodeType}</h3>
                <p>
                  {isUdpRecipe
                    ? "The Client sends encrypted datagrams to the UDP listener on Server B."
                    : "The Client connects to the public address of Server B through its WaterWall transport listener."}
                </p>
              </div>
            </div>
            <div className="field-grid">
              <label className="field">
                <span>Destination server address</span>
                <input
                  autoComplete="off"
                  placeholder="Public IP address or hostname of Server B"
                  value={serverAddress}
                  onChange={(event) => setServerAddress(event.target.value)}
                  required
                />
                <small>WaterWall mapping: Client / remote-transport / {connectorNodeType} / settings.address. Enter an address reachable from the Client server.</small>
              </label>
            </div>

            <div className="form-section-title local-section">
              <span className="step-number">2</span>
              <div>
                <h3>Server B / remote-entry — {listenerNodeType}</h3>
                <p>
                  {isUdpRecipe
                    ? "This UDP listener receives the encrypted datagrams from the Client. Its port is also the destination port used by the Client connector."
                    : "This TCP listener accepts the encrypted transport connection from the Client. Its port is also the destination port used by the Client connector."}
                </p>
              </div>
            </div>
            <div className="field-grid">
              <label className="field">
                <span>WaterWall listener bind address on Server B</span>
                <input
                  autoComplete="off"
                  placeholder="Wildcard IP or local interface IP"
                  value={serverListenAddress}
                  onChange={(event) => setServerListenAddress(event.target.value)}
                  required
                />
                <small>WaterWall mapping: Server / remote-entry / {listenerNodeType} / settings.address. Choose a wildcard address or an IP assigned to Server B.</small>
              </label>
              <label className="field">
                <span>WaterWall listener port on Server B</span>
                <input
                  inputMode="numeric"
                  type="number"
                  min="1024"
                  max="65535"
                  placeholder="Enter the Server B transport listener port"
                  value={serverPort}
                  onChange={(event) => setServerPort(event.target.value)}
                  required
                />
                <small>WaterWall mapping: Server / remote-entry / {listenerNodeType} / settings.port. The Client / remote-transport / {connectorNodeType} uses this same port.</small>
              </label>
            </div>

            <div className="form-section-title local-section">
              <span className="step-number">3</span>
              <div>
                <h3>Server B / local-service — {connectorNodeType}</h3>
                <p>
                  {isUdpRecipe
                    ? "After decrypting each datagram, Server B forwards it to the final UDP service at this address and port."
                    : "After decrypting the tunnel traffic, Server B connects to the final service at this address and port."}
                </p>
              </div>
            </div>
            <div className="field-grid">
              <label className="field">
                <span>Final service address</span>
                <input
                  autoComplete="off"
                  placeholder="IP address or hostname reachable from Server B"
                  value={destinationAddress}
                  onChange={(event) => setDestinationAddress(event.target.value)}
                  required
                />
                <small>WaterWall mapping: Server / local-service / {connectorNodeType} / settings.address. Enter the actual service destination; wildcard bind addresses are not valid connector destinations.</small>
              </label>
              <label className="field">
                <span>Final service port</span>
                <input
                  inputMode="numeric"
                  type="number"
                  min="1"
                  max="65535"
                  placeholder={`${transportLabel} port where the final service listens`}
                  value={destinationPort}
                  onChange={(event) => setDestinationPort(event.target.value)}
                  required
                />
                <small>WaterWall mapping: Server / local-service / {connectorNodeType} / settings.port. This can match the Client listener port when that is your intended forwarding setup.</small>
              </label>
            </div>

            <div className="form-section-title local-section">
              <span className="step-number">4</span>
              <div>
                <h3>Client / local-entry — {listenerNodeType}</h3>
                <p>
                  {isUdpRecipe
                    ? "This UDP listener receives datagrams sent by users or applications to the Client server."
                    : "This TCP listener accepts connections from users or applications on the Client server."}
                </p>
              </div>
            </div>
            <div className="field-grid">
              <label className="field">
                <span>Client listener bind address</span>
                <input
                  autoComplete="off"
                  placeholder="Wildcard IP or local interface IP"
                  value={clientListenAddress}
                  onChange={(event) => setClientListenAddress(event.target.value)}
                  required
                />
                <small>WaterWall mapping: Client / local-entry / {listenerNodeType} / settings.address. Choose a wildcard address or an IP assigned to the Client server.</small>
              </label>
              <label className="field">
                <span>Client listener port</span>
                <input
                  inputMode="numeric"
                  type="number"
                  min="1024"
                  max="65535"
                  placeholder={`Public ${transportLabel} port for users`}
                  value={localPort}
                  onChange={(event) => setLocalPort(event.target.value)}
                  required
                />
                <small>WaterWall mapping: Client / local-entry / {listenerNodeType} / settings.port. Users and applications send traffic to this {transportLabel} port.</small>
              </label>
            </div>

            {isUdpRecipe && (
              <div className="alert warning-alert" role="note">
                <strong>UDP delivery behavior</strong>
                <span>UDP does not guarantee delivery, ordering, or retransmission. The selected WaterWall Encryption mode sends one datagram record per packet; oversized datagrams are dropped whole instead of being split.</span>
              </div>
            )}
            <div className="alert warning-alert" role="note">
              <strong>Listener exposure</strong>
              <span>Any listener bound to all interfaces may be reachable from the internet. Configure host and provider firewalls deliberately. Restrict the WaterWall transport port to the Client server where practical.</span>
            </div>

            <div className="form-actions">
              <button className="primary-button" type="submit" disabled={building}>
                {building
                  ? editingCurrentTunnel ? "Saving tunnel changes..." : "Applying configuration and starting Core..."
                  : editingCurrentTunnel ? "Save Changes & Restart Core" : "Apply & Start on This Server"}
              </button>
              <span className="muted small-copy">
                This installs and starts only the selected local endpoint.
              </span>
            </div>
          </form>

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

              {result.ok && result.peer_package && (
                <>
                  <div className="alert success-result">
                    <strong>{result.local_role === "client" ? "Client" : "Server"} endpoint applied locally</strong>
                    <span>The matching Core configuration has been saved and the local Core service is running.</span>
                  </div>
                  <button
                    className="download-card partner-download"
                    type="button"
                    onClick={() => downloadJson("waterwall-manager2-partner-package.json", result.peer_package)}
                  >
                    <span className="download-symbol">↓</span>
                    <strong>Download partner package</strong>
                    <small>Import this file in Manager 2 on the other server.</small>
                  </button>
                  <div className="alert warning-alert">
                    <strong>Protect this package</strong>
                    <span>
                      It contains the shared encryption secret and both matched endpoint configurations.
                      Transfer it only through a trusted channel or private VPN, then import it in the other server's Manager 2 panel.
                    </span>
                  </div>
                  {result.warnings?.map((warning, index) => (
                    <p className="warning-line" key={index}>{warning}</p>
                  ))}
                  <button type="button" className="text-button" onClick={clearGeneratedConfigs}>
                    Clear package data from this page
                  </button>
                </>
              )}
            </section>
          )}

          <section className="partner-import-card">
            <div>
              <p className="eyebrow">SECOND SERVER</p>
              <h3>Import a partner package</h3>
              <p className="muted">
                On the other server, open its Manager 2 panel and import the package downloaded from the first server.
                Manager 2 checks the complete pair before applying the matching local side.
              </p>
            </div>
            <label className="secondary-button import-package-button">
              {importBusy ? "Importing and starting Core..." : "Import partner package"}
              <input
                type="file"
                accept=".json,application/json"
                disabled={importBusy || building || coreBusy}
                onChange={(event) => void importPeerPackage(event)}
              />
            </label>
          </section>
          {connectionError && (
            <div className="alert error-alert" role="alert">
              <strong>Setup could not be completed</strong>
              <span>{connectionError}</span>
              <button type="button" className="inline-link" onClick={() => setTab("logs")}>
                Open Logs &amp; Diagnostics
              </button>
            </div>
          )}
        </section>
      ) : tab === "servers" ? (
        <section className="panel-card pairing-panel">
          <div className="section-heading">
            <div>
              <p className="eyebrow">SERVER IDENTITY</p>
              <h2>Pair two Manager installations</h2>
              <p className="muted">
                Create a short-lived invitation on one server, then verify and connect from the other server.
              </p>
            </div>
            <span className="recipe-icon" aria-hidden="true">⇄</span>
          </div>

          <div className="privacy-note pairing-security-note">
            <strong>Before pairing</strong>
            <span>
              The panel uses direct HTTP. Restrict panel access to trusted administrator IPs or a private VPN.
              Invitation codes are temporary bearer secrets. Compare the inviter fingerprint through a separate trusted channel;
              a fingerprint shown inside the copied code alone does not prove who sent it.
            </span>
          </div>

          <div className="pairing-two-column">
            <section className="pairing-section">
              <p className="eyebrow">ON THIS SERVER</p>
              <h3>Create an invitation</h3>
              <p className="muted">
                Choose the address other administrators can reach for this panel and the role the other server will use.
                The invitation uses this panel's existing port and private path.
              </p>
              <form className="pairing-form" onSubmit={(event) => void createPairingInvitation(event)}>
                <label className="field">
                  <span>Address of this panel, reachable from the other server</span>
                  <input
                    value={pairingHost}
                    onChange={(event) => setPairingHost(event.target.value)}
                    placeholder="Public IP address or trusted VPN hostname"
                    autoComplete="off"
                    required
                    disabled={pairingBusy}
                  />
                </label>
                <label className="field">
                  <span>Role assigned to the other server</span>
                  <select
                    value={pairingRemoteRole}
                    onChange={(event) => setPairingRemoteRole(event.target.value as "" | "client" | "server")}
                    required
                    disabled={pairingBusy}
                  >
                    <option value="">Choose the other server's role</option>
                    <option value="client">Client</option>
                    <option value="server">Server</option>
                  </select>
                </label>
                <button className="primary-button" type="submit" disabled={pairingBusy || !pairingHost.trim() || !pairingRemoteRole}>
                  {pairingBusy ? "Creating invitation..." : "Create one-time invitation"}
                </button>
              </form>

              {pairingInvitation && (
                <div className="pairing-invitation-output">
                  <div className="pairing-meta-grid">
                    <div><span>Invitation for</span><strong>{pairingInvitation.remote_role === "client" ? "Client" : "Server"}</strong></div>
                    <div><span>Expires</span><strong>{formatDate(new Date(pairingInvitation.expires_at * 1000).toISOString())}</strong></div>
                    <div><span>Inviter fingerprint</span><code>{pairingInvitation.fingerprint}</code></div>
                  </div>
                  <label className="field">
                    <span>Temporary connection code</span>
                    <textarea
                      value={pairingInvitation.code}
                      readOnly
                      rows={4}
                      spellCheck={false}
                      onFocus={(event) => event.currentTarget.select()}
                    />
                    <small>This code can be used once. Keep it private and do not post it in issues, logs, or public chats.</small>
                  </label>
                  <button type="button" className="secondary-button" onClick={() => void copyPairingInvitation()}>
                    Copy invitation code
                  </button>
                </div>
              )}
            </section>

            <section className="pairing-section">
              <p className="eyebrow">ON THE OTHER SERVER</p>
              <h3>Join with an invitation</h3>
              <p className="muted">
                Paste the temporary code received privately. Manager 2 validates its signature and expiry before connecting.
              </p>
              <label className="field">
                <span>Connection code</span>
                <textarea
                  value={pairingCode}
                  onChange={(event) => {
                    setPairingCode(event.target.value);
                    setPairingPreview(null);
                    setPairingExpectedFingerprint("");
                    setPairingError("");
                  }}
                  placeholder="Paste the WWM2 connection code"
                  rows={4}
                  spellCheck={false}
                  disabled={pairingBusy}
                />
              </label>
              <button type="button" className="secondary-button" onClick={() => void previewPairingCode()} disabled={pairingBusy || !pairingCode.trim()}>
                {pairingBusy ? "Checking..." : "Check invitation"}
              </button>

              {pairingPreview && (
                <div className="pairing-preview">
                  <div className="pairing-meta-grid">
                    <div><span>Inviting Manager</span><strong>{pairingPreview.manager_id}</strong></div>
                    <div><span>Address</span><strong>{pairingPreview.endpoint.host}:{pairingPreview.endpoint.port}</strong></div>
                    <div><span>Assigned role</span><strong>{pairingPreview.remote_role === "client" ? "Client" : "Server"}</strong></div>
                    <div><span>Expires</span><strong>{formatDate(new Date(pairingPreview.expires_at * 1000).toISOString())}</strong></div>
                  </div>
                  <div className="fingerprint-value">
                    <span>Fingerprint contained in this invitation</span>
                    <code>{pairingPreview.fingerprint}</code>
                  </div>
                  <label className="field">
                    <span>Fingerprint confirmed separately with the inviter</span>
                    <input
                      value={pairingExpectedFingerprint}
                      onChange={(event) => setPairingExpectedFingerprint(event.target.value)}
                      placeholder="sha256:..."
                      autoComplete="off"
                      spellCheck={false}
                      disabled={pairingBusy}
                    />
                    <small>Get this value from the administrator through a separate trusted channel, not from the invitation code or this preview.</small>
                  </label>
                  <button
                    type="button"
                    className="primary-button"
                    disabled={pairingBusy || pairingExpectedFingerprint.trim() !== pairingPreview.fingerprint}
                    onClick={() => void connectPairedServer()}
                  >
                    {pairingBusy ? "Pairing..." : "Verify fingerprint and connect"}
                  </button>
                </div>
              )}
            </section>
          </div>

          {pairingError && <div className="alert error-alert" role="alert">{pairingError}</div>}
          {pairingNotice && <div className="inline-success pairing-notice" role="status">{pairingNotice}</div>}

          <section className="paired-peers-section">
            <div className="section-heading">
              <div>
                <p className="eyebrow">SAVED IDENTITIES</p>
                <h3>Paired servers</h3>
                <p className="muted">Only verified public identities and assigned endpoint roles are shown.</p>
              </div>
              <button type="button" className="secondary-button" onClick={() => void refreshPairingPeers()} disabled={pairingPeersLoading}>
                {pairingPeersLoading ? "Refreshing..." : "Refresh"}
              </button>
            </div>
            {pairingPeers.length === 0 ? (
              <p className="empty-state pairing-empty">{pairingPeersLoading ? "Loading paired identities..." : "No paired servers have been saved on this installation."}</p>
            ) : (
              <div className="paired-peer-list">
                {pairingPeers.map((peer) => (
                  <article className="paired-peer-card" key={peer.manager_id}>
                    <div>
                      <strong>{peer.manager_id}</strong>
                      <code>{peer.fingerprint}</code>
                    </div>
                    <div><span>Local role</span><strong>{peer.local_role === "client" ? "Client" : "Server"}</strong></div>
                    <div><span>Peer role</span><strong>{peer.peer_role === "client" ? "Client" : "Server"}</strong></div>
                    <div><span>Paired</span><strong>{formatDate(new Date(peer.paired_at * 1000).toISOString())}</strong></div>
                    <div className="paired-peer-actions">
                      <button
                        type="button"
                        className="secondary-button"
                        disabled={pairingBusy}
                        onClick={() => void forgetPairedServer(peer)}
                      >
                        Forget on this server
                      </button>
                    </div>
                  </article>
                ))}
              </div>
            )}
          </section>

          <div className="alert warning-alert" role="note">
            <strong>Pairing does not deploy a tunnel</strong>
            <span>
              This step records the two Manager identities only. Create the desired tunnel in New Tunnel, then use the existing
              partner-package workflow to apply the matching Core endpoint on the other server. Pairing grants no shell access,
              firewall changes, or remote Core control.
            </span>
          </div>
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
