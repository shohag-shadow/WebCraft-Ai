import asyncio
import os
import signal
import subprocess
import sys

import uvicorn


def start_worker() -> subprocess.Popen:
    return subprocess.Popen(
        [
            sys.executable,
            "-m",
            "celery",
            "-A",
            "services.celery:celery_app",
            "worker",
            "--loglevel=info",
            "--pool=solo",
        ]
    )


async def serve(worker: subprocess.Popen) -> None:
    server = uvicorn.Server(
        uvicorn.Config(
            "main:app",
            host="0.0.0.0",
            port=int(os.environ.get("PORT", "10000")),
            proxy_headers=True,
            forwarded_allow_ips="*",
        )
    )
    server_task = asyncio.create_task(server.serve())
    try:
        while not server_task.done():
            return_code = worker.poll()
            if return_code is not None:
                server.should_exit = True
                await server_task
                raise RuntimeError(
                    f"Celery worker exited unexpectedly with status {return_code}."
                )
            await asyncio.sleep(1)
        await server_task
    finally:
        server.should_exit = True


def stop_worker(worker: subprocess.Popen) -> None:
    if worker.poll() is not None:
        return
    worker.send_signal(signal.SIGTERM)
    try:
        worker.wait(timeout=20)
    except subprocess.TimeoutExpired:
        worker.kill()
        worker.wait()


def main() -> None:
    worker = start_worker()
    try:
        asyncio.run(serve(worker))
    finally:
        stop_worker(worker)


if __name__ == "__main__":
    main()
