"""Private desktop entry point. stdout is the protocol with the Tauri parent."""
import asyncio
import os
import socket
import sys
import threading

import uvicorn
from fastapi import HTTPException

from .. import store, backup
from ..app import app, Model, workspace_ready
from . import gpu_setup


class Setup(Model):
    models: bool
    repair: bool = False


@app.get('/api/desktop/setup')
def setup_status():
    return gpu_setup.status()


@app.post('/api/desktop/setup')
def start_setup(options: Setup):
    try:
        if busy():
            raise RuntimeError('Finish active jobs before starting GPU setup.')
        return gpu_setup.start(options.models, options.repair)
    except RuntimeError as error:
        raise HTTPException(status_code=409, detail=str(error)) from error


def busy():
    return backup.busy.is_set() or gpu_setup.running() or bool(store.query(
        "select 1 from jobs where state in ('queued','running','pausing','stopping') limit 1"
    ))


def watch_parent(server):
    # The parent keeps this pipe open for the lifetime of its window.
    while command := os.read(sys.stdin.fileno(), 1):
        if command == b'?':
            try:
                active = busy()
            except Exception:
                # A failed check must never authorize a silent close.
                active = True
            print('STUDIO_BUSY', int(active), flush=True)
    server.should_exit = True


async def announce(server, port):
    while not server.started:
        await asyncio.sleep(.05)
    print('STUDIO_READY', port, flush=True)


async def main():
    os.environ.update(PYTHONUTF8='1', PYTHONNOUSERSITE='1')
    gpu_setup.configure()
    if not workspace_ready:
        raise RuntimeError('Missing desktop UI. Run npm run build --prefix frontend.')
    with socket.socket() as sock:
        sock.bind(('127.0.0.1', 0))
        port = sock.getsockname()[1]
        server = uvicorn.Server(uvicorn.Config(
            app, host='127.0.0.1', port=port, access_log=False,
            proxy_headers=False, timeout_graceful_shutdown=2
        ))
        threading.Thread(target=watch_parent, args=(server,), daemon=True).start()
        reporter = asyncio.create_task(announce(server, port))
        try:
            await server.serve(sockets=[sock])
        finally:
            reporter.cancel()


if __name__ == '__main__':
    asyncio.run(main())
