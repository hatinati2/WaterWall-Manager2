# Local Development

Manager 2 currently has a local-only FastAPI API and an English React/Vite preview panel. It is not a production deployment package.

## Requirements

- Python 3.12
- Node.js 22 and npm
- A local development machine

## Start the API

From the repository root:

\`\`\`bash
python -m venv .venv
source .venv/bin/activate
python -m pip install -r backend/requirements.txt
PYTHONPATH=backend uvicorn waterwall_manager2.api:app --host 127.0.0.1 --port 8000
\`\`\`

The API binds to loopback only. Do not change the host to \`0.0.0.0\`: authentication, remote session management, CSRF protection, host ownership, and remote authorization have not been implemented.

## Start the panel

In another terminal:

\`\`\`bash
cd frontend
npm install
npm run dev
\`\`\`

Open \`http://127.0.0.1:5173\`.

The panel and all product messages are English-only and LTR. Persian installation and operating guides are kept separately in \`docs/fa/\`.

## Available preview features

- Generate a matched Client and Server configuration for \`tcp.encrypted-forward\`.
- Download either generated configuration as JSON.
- View recent structured diagnostic events.
- Filter events by severity.
- Copy or download a sanitized diagnostics report for manual sharing.

Generated configs contain a shared secret and are held in browser memory until cleared or the page is closed. Store downloaded files securely.

## Diagnostics scope

The initial diagnostic store is an in-memory ring buffer of up to 500 events. It is cleared when the API process restarts. The export contains up to 200 recent events. It does not contain raw configs, passwords, private keys, server addresses or exception messages.

The panel does not automatically transmit logs to a remote support service. The user must explicitly copy or download the sanitized report and send it through an approved private support channel.

## Not production-ready

Do not expose the API or Vite preview to a public network. The preview has no user authentication, multi-user access control, TLS termination, persistent log storage, installer, server agent, remote deployment, or live Core lifecycle management. No server is modified by this preview.
