# Local Development and Panel Deployment

Manager 2 includes a beginner-first panel and an Ubuntu installer that installs the panel and official WaterWall Core v1.6.4 in one run. The panel can apply one endpoint locally, manage its Core systemd service, and import/export a strictly validated partner package for the other Manager 2 installation.

## Requirements

- Python 3.11 or newer
- Node.js 20 or newer and npm
- Git
- Ubuntu 24.04 or newer for the installer
- Linux x64 or ARM64 for the pinned Core release
- A free TCP port from 1024 through 65535 for the panel

## Local development

From the repository root, create a Python environment and install the backend dependencies:

~~~bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r backend/requirements.txt
~~~

Start the API in local development mode:

~~~bash
WATERWALL_MANAGER2_DEV_MODE=1 PYTHONPATH=backend uvicorn waterwall_manager2.api:app --host 127.0.0.1 --port 8000
~~~

In another terminal:

~~~bash
cd frontend
npm install
npm run dev
~~~

Open:

~~~text
http://127.0.0.1:5173/manager2/
~~~

Development mode is restricted to loopback clients and bypasses administrator login only for local testing. Never enable WATERWALL_MANAGER2_DEV_MODE on a remotely reachable service. The Core control broker is provisioned only by the production installer; unit tests inject a fixed-scope control adapter.

## One-step production installation

The supported panel URL is:

~~~text
http://SERVER_IP:PORT/PRIVATE_PATH/
~~~

The URL uses a server IP address, an explicitly selected free TCP port, and an installer-generated random path. No domain or DNS record is required.

On supported Ubuntu systems, run:

~~~bash
curl -fsSL https://raw.githubusercontent.com/hatinati2/WaterWall-Manager2/main/scripts/install.sh | sudo bash
~~~

The installer checks required tools, downloads the pinned official WaterWall Core v1.6.4 release for Linux x64 or ARM64, verifies its published SHA-256 digest and executable version, then provisions one administrator account, generates a random path and session signing secret, builds the frontend, installs the backend into a virtual environment, creates the restricted panel service, creates the Core service and the narrow Unix-socket control broker, and checks the panel health endpoint. Core and panel are installed in the same run.

To install a specific branch:

~~~bash
curl -fsSL https://raw.githubusercontent.com/hatinati2/WaterWall-Manager2/main/scripts/install.sh | sudo env WATERWALL_MANAGER2_INSTALL_BRANCH=feat/first-tcp-encrypted-forward-recipe bash
~~~

The installer does not install operating-system packages, modify firewall rules, open ports, change routes, modify sysctl or network interfaces, or alter existing unrelated WaterWall services. The Core service is not started until the user applies a supported Recipe from the panel.

## In-place updates

For an existing installation created by the supported Manager 2 installer, update each server separately with:

~~~bash
curl -fsSL https://raw.githubusercontent.com/hatinati2/WaterWall-Manager2/main/scripts/update.sh | sudo bash
~~~

The updater validates the existing installation layout, prepares the new source and frontend before switching, builds the replacement Python virtual environment at its final path, then restarts the panel only if it was active before the update. A local health check is required; if it fails, the previous application source and Python environment are restored.

The updater preserves the administrator username/password hash, HTTP port, private URL path, session signing secret, Core binary and manifest, Core runtime files, and systemd service definitions. Existing signed panel sessions remain valid because the session secret is preserved. In-memory Diagnostics are cleared when the panel process restarts. The updater does not update the pinned Core binary, change firewall rules, modify host networking, or restart the Core service.

Run the command once on each server. Do not rerun the initial `scripts/install.sh` command on an existing installation; that installer intentionally refuses to overwrite one. The updater targets the current `main` branch by default. To update a named branch explicitly, set `WATERWALL_MANAGER2_UPDATE_BRANCH` before invoking the script.

## Normal two-server workflow

1. Install Manager 2 on Server A and Server B using the same installer. Each server gets its own private panel URL and administrator account.
2. Open the Manager 2 panel on Server A. Choose the TCP forwarding goal, select **Client** as the local role, enter the remote Server B address/port, final service address/port, and the Client-side local listener port.
3. Choose **Apply & Start on This Server**. Manager 2 regenerates the canonical Client/Server pair, writes only the Client side to Server A, and starts the local Core service.
4. Download the partner package from Server A. It contains both matched endpoint configurations and the shared encryption secret. Treat it as sensitive.
5. Transfer the package to Server B through a trusted channel, such as SCP over SSH or a private VPN. Sign in to the Manager 2 panel on Server B and choose **Import partner package**.
6. Server B validates the package by regenerating the exact allowlisted Recipe pair, applies only the Server side, and starts its local Core service.
7. Use the Client-side local listener from your application. Use the Core status card and Start/Stop/Restart controls to manage the local service on either panel.

The partner package is not arbitrary WaterWall JSON. It has a strict schema, a fixed Recipe ID/version and both configurations; Manager 2 rejects changed topology, unknown fields, mismatched values or unrecognized packages. It carries the shared secret, so never send it through a public issue or untrusted chat.

The second endpoint is not deployed over SSH automatically. The user transfers the package and imports it on the other server. This keeps remote credentials and arbitrary shell execution out of the panel.

## Core service and privilege boundary

The Core runs under the dedicated unprivileged `waterwall-manager2` service account. A root-owned Unix-socket broker accepts only four fixed actions from that account: `status`, `start`, `stop`, and `restart`, after checking the peer UID. The panel does not receive sudo permission and keeps `NoNewPrivileges=true`.

The generated Core runtime settings disable splice, TCP tuning and automatic BBR changes. The installer and panel do not add firewall rules or mutate routes, NAT, sysctl, interfaces or other WaterWall services. Listener ports are restricted to 1024-65535 so Core does not need root privileges to bind them.

## HTTP security requirements

The owner requires a direct HTTP URL. HTTP does not encrypt administrator passwords or session cookies in transit. A random path and administrator login do not encrypt HTTP traffic.

Before remote use, restrict the selected TCP port to trusted administrator IP addresses at both the host firewall and the VPS/provider firewall. A private VPN or isolated management network is strongly recommended. The installer does not open the port automatically.

The generated private URL path must be treated as sensitive. Uvicorn access logging is disabled so the path is not written to ordinary HTTP access logs. Do not paste the full URL into public GitHub Issues, screenshots, or support logs.

## Available preview features

- English-only administrator login and panel UI.
- Goal-first Wizard for the encrypted TCP forwarding Recipe.
- Apply and start one local endpoint from the panel.
- Export/import the strictly validated partner package on the other Manager 2 panel.
- Local Core status and Start/Stop/Restart controls.
- Logs & Diagnostics with severity filters, event codes, component names, timestamps, and Request IDs.
- Sanitized support report copy/download.

The partner package contains the shared secret. Store and transfer it securely. The panel applies only one local side at a time; the partner package is the handoff artifact for the second endpoint.

## Diagnostics scope

The initial diagnostic store is an in-memory ring buffer of up to 500 events. It is cleared when the API process restarts. The export contains up to 200 recent events. It does not contain raw configs, passwords, private keys, server addresses or exception messages.

The panel does not automatically transmit logs to a remote support service. The user must explicitly copy or download the sanitized report and send it through an approved private support channel.

## Production service commands

Panel service status and logs:

~~~bash
sudo systemctl status waterwall-manager2.service
sudo journalctl -u waterwall-manager2.service -n 100 --no-pager
sudo systemctl restart waterwall-manager2.service
~~~

Core is managed from the panel. Its fixed local unit is `waterwall-manager2-core.service`; the control broker is `waterwall-manager2-core-control.service`. Do not operate these services manually while the panel is changing a configuration. The broker exposes no arbitrary command interface.

## Runtime validation evidence and limits

The GitHub Actions installer smoke test installs the official v1.6.4 binary and panel on a disposable Ubuntu runner, creates two independent Core processes, applies the canonical Client/Server pair, and sends binary TCP data through the encrypted chain to a loopback echo service. The returned bytes must match exactly. The test also exercises Start, Restart and Stop through the Manager 2 API and checks the final stopped state.

This proves that the pinned Core binary accepts this Recipe and carries application data in the isolated same-host CI environment. It does **not** prove two independent VPS deployments, public-network reachability, provider firewall configuration, long-duration operation, performance or production readiness. The panel intentionally does not auto-open ports or configure remote firewalls.

## Diagnostics and limitations

- Diagnostic events are held in memory (up to 500) and clear when the API restarts.
- Reports are user-initiated exports; no automatic remote support upload exists.
- Manager 2 does not yet deploy a partner package through an SSH Agent.
- Automated uninstall, backup/restore, persistent diagnostic history, multi-user roles and long-duration/performance qualification remain future work. The in-place application updater is covered by the isolated installer smoke test, but has not yet been run against the owner's VPS installations.

Do not expose a development server publicly. Restrict HTTP panel access to trusted source IPs or a private VPN.
