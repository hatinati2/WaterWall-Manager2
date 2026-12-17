# Local Development and Panel Deployment

Manager 2 includes a local development panel and an Ubuntu installer for a path-mounted HTTP panel. The installer provisions the panel and the official WaterWall Core v1.6.4 in one run.

## Requirements

- Python 3.11 or newer
- Node.js 20 or newer and npm
- Git
- Ubuntu 24.04 or newer for the installer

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

Development mode is restricted to loopback clients and bypasses administrator login only for local testing. Never enable WATERWALL_MANAGER2_DEV_MODE on a remotely reachable service.

## Production installation

The supported production panel URL is:

~~~text
http://SERVER_IP:PORT/PRIVATE_PATH/
~~~

The URL uses a server IP address, an explicitly selected HTTP port, and an installer-generated random path. No domain or DNS record is required.

On supported Ubuntu systems, run:

~~~bash
curl -fsSL https://raw.githubusercontent.com/hatinati2/WaterWall-Manager2/main/scripts/install.sh | sudo bash
~~~

The installer checks required tools, downloads the pinned official WaterWall Core v1.6.4 release for Linux x64 or ARM64, verifies its published SHA-256 digest and executable version, then provisions one administrator account, generates a random path and session signing secret, builds the frontend, installs the backend into a virtual environment, creates a restricted systemd panel service, and checks its local health endpoint. Core and panel are installed in the same run.

To install a specific branch:

~~~bash
curl -fsSL https://raw.githubusercontent.com/hatinati2/WaterWall-Manager2/main/scripts/install.sh | sudo env WATERWALL_MANAGER2_INSTALL_BRANCH=feat/first-tcp-encrypted-forward-recipe bash
~~~

The installer does not install operating-system packages, modify firewall rules, open ports, change routes, modify sysctl or network interfaces, create or activate a tunnel, or alter existing unrelated WaterWall services. The pinned Core binary is installed under /opt/waterwall-manager2/core and is not yet started or configured by this preview.

## HTTP security requirements

The owner requires a direct HTTP URL. HTTP does not encrypt administrator passwords or session cookies in transit. A random path and administrator login do not encrypt HTTP traffic.

Before remote use, restrict the selected TCP port to trusted administrator IP addresses at both the host firewall and the VPS/provider firewall. A private VPN or isolated management network is strongly recommended. The installer does not open the port automatically.

The generated private URL path must be treated as sensitive. Uvicorn access logging is disabled so the path is not written to ordinary HTTP access logs. Do not paste the full URL into public GitHub Issues, screenshots, or support logs.

## Available preview features

- English-only administrator login and panel UI.
- Goal-first Wizard for the encrypted TCP forwarding Recipe.
- Matched Client and Server configuration generation.
- JSON downloads for both endpoint configurations.
- Logs & Diagnostics with severity filters, event codes, component names, timestamps, and Request IDs.
- Sanitized support report copy/download.

The generated configs contain a shared secret and are held in browser memory until cleared or the page is closed. Store downloaded files securely.

## Diagnostics scope

The initial diagnostic store is an in-memory ring buffer of up to 500 events. It is cleared when the API process restarts. The export contains up to 200 recent events. It does not contain raw configs, passwords, private keys, server addresses or exception messages.

The panel does not automatically transmit logs to a remote support service. The user must explicitly copy or download the sanitized report and send it through an approved private support channel.

## Production service commands

~~~bash
sudo systemctl status waterwall-manager2.service
sudo journalctl -u waterwall-manager2.service -n 100 --no-pager
sudo systemctl restart waterwall-manager2.service
~~~

HTTP access logging is disabled to avoid recording the private URL path. Application diagnostic events are separate and do not contain raw exception messages or configuration payloads.

## Not yet implemented or proven

- Core runtime configuration, service lifecycle management, and remote endpoint deployment from the panel.
- Exact generated-config acceptance by the installed Core binary.
- Exact-binary configuration acceptance.
- Core runtime startup, protocol handshake, application traffic, health, rollback, or performance tests.
- Persistent diagnostic history; current events are held in memory.
- Automatic remote support-report submission.
- Multi-user authentication and role management.
- A tested upgrade/uninstall workflow.

Do not expose a development server publicly. The production server requires a valid installer path and configured single-admin authentication.
