"""Keep the server process group within the lifetime of the owning stage's stdin pipe."""
import contextlib
import os
import select
import signal
import subprocess
import sys
import time


def supervise(command):
    stop=False
    def request_stop(signum,frame):
        nonlocal stop
        stop=True
    signal.signal(signal.SIGTERM,request_stop)
    signal.signal(signal.SIGINT,request_stop)
    server=subprocess.Popen(command,stdin=subprocess.DEVNULL,start_new_session=True)
    try:
        while not stop:
            status=server.poll()
            if status is not None:
                return status
            ready,_,_=select.select([sys.stdin],[],[],.5)
            if ready and not os.read(sys.stdin.fileno(),1):
                return 0
    finally:
        with contextlib.suppress(ProcessLookupError):
            os.killpg(server.pid,signal.SIGTERM)
        deadline=time.monotonic()+20
        group_visible=True
        while time.monotonic()<deadline:
            server.poll()
            try: os.killpg(server.pid,0)
            except ProcessLookupError:
                group_visible=False
                break
            except PermissionError:
                if sys.platform!="darwin":
                    raise
                if server.returncode is None:
                    time.sleep(.1)
                    continue
                # A reaped process group probe can return EPERM.
                group_visible=False
                break
            time.sleep(.2)
        if group_visible:
            with contextlib.suppress(ProcessLookupError):
                os.killpg(server.pid,signal.SIGKILL)
        server.wait()


if __name__=="__main__":
    raise SystemExit(supervise(sys.argv[1:]))
