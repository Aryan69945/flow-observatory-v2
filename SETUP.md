# Cybersecurity development workspace

## Start on this computer

From the project directory in PowerShell, run the following when ports 8000 and 5173 are free.

```powershell
.\.venv\Scripts\python.exe start.py
```

Open http://127.0.0.1:5173 for the Flow Observatory dashboard or http://127.0.0.1:8000/docs for the interactive API. Ctrl+C stops both processes started by the launcher. Settings come from .env, with defaults in backend.py. SQLite uses data/workspace.sqlite3. Uploads return a byte count. The smoke test reads a locally generated PCAP using Scapy.

## Recreate on Windows x64

Use CPython 3.12 and Node.js 24 with npm 11. Place GeneratedLabelledFlows.zip and its .md5 in Downloads. From the project root, run the following in PowerShell. The requirements file pins Python packages. Install the chosen PyTorch build first so the version pin preserves that build.

```powershell
py -3.12 -m venv .venv
$python = '.\.venv\Scripts\python.exe'
& $python -m pip install torch==2.9.1 --index-url https://download.pytorch.org/whl/cu128
& $python -m pip install -r requirements.txt
npm ci
Copy-Item .env.example .env
& $python -m pip check
& $python prepare.py
& $python train.py
& $python audit_clock.py
& $python validate.py
& $python -m pytest -qs
npm run build
& $python start.py
```

For CPU-only hardware, replace cu128 with cpu in the PyTorch index URL. The tensor test chooses CUDA when available. This machine uses project-local npm under .tools with the existing Node runtime. Here, `node .tools/package/bin/npm-cli.js` accepts the same arguments as `npm`.

## Connectivity checks

With both servers running, request http://127.0.0.1:5173/api/health through Vite. A ready response includes a successful SQLite query. The browser uses Axios for HTTP and supports WebSockets natively. The socket at ws://127.0.0.1:5173/api/ws sends a readiness message and closes. Use POST /api/uploads with a multipart field named file to test upload handling. Vite uses the WebAssembly distribution of Rollup for compatibility with Windows Application Control.


## Windows loopback capture prerequisite

Historical replay uses the existing environment. For Live Capture, install the signed Windows Npcap driver with administrator approval, following the [Npcap installation guide](https://npcap.com/guide/npcap-users-guide.html). The normal modern Npcap loopback device is sufficient. Keep Windows security protections enabled. If the driver is configured for administrator-only capture, use an authorized account with capture access.

Restart the backend after installation so Scapy can load the driver. In the project directory run the existing launcher, then open Live Capture and select Start capture. For an automated physical test, stop any current capture and run the following while both servers are running.

```powershell
.\.venv\Scripts\python.exe check_live.py
```

The probe exercises the dashboard proxy and WebSocket, attempts physical capture, runs the mixed HTTP pattern, reports measurements and closes the session. It exits unsuccessfully if no live inference was verified. During development, Npcap and the exact loopback capture device were unavailable. Windows Packet Monitor returned Access is denied, opening a raw Winsock socket returned WinError 10013 and WSL was absent. The HTTP generator can be tested separately when capture is unavailable.

## Dataset upload workspace

Use the same launcher from the project root. The default landing page is Upload dataset at http://127.0.0.1:5173/. The first startup creates data/uploads. Keep one Uvicorn worker and use the local Vite proxy. Uploaded analysis requires the saved CICIDS2017 model files and sufficient disk for inspection. Npcap is needed only for physical capture. The subsequent Windows integration run successfully opened NPF_Loopback and classified completed HTTP flows.

Run the virtual environment Python with -m pytest -q, check_upload_ui.py, check_integration.py and check_live.py. The Edge browser probe uses a temporary profile and deletes its generated upload. Run the probes sequentially while the servers are up. For capacities, profiles and API payloads see [Upload platform](UPLOAD_PLATFORM.md).

For current live capture, receiver controls, traffic scenarios and evaluation, see [Live detection lab](LIVE_LAB.md).

