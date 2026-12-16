"""Best-effort, ten-second sampling of the GPU owned by the judge service."""
import csv
import math
from contextlib import contextmanager
from pathlib import Path
import shutil
import subprocess
import threading
import time


def service_gpu(tool, owned_pids):
    try:
        query = subprocess.run(
            [tool, "--query-compute-apps=pid,gpu_uuid", "--format=csv,noheader,nounits"],
            capture_output=True, text=True, timeout=4, check=True)
        ids = set()
        for row in csv.reader(query.stdout.splitlines(), skipinitialspace=True):
            if len(row) == 2 and row[0].strip().isdecimal() and int(row[0]) in owned_pids:
                ids.add(row[1].strip())
        if len(ids) == 1:
            return ids.pop()
    except (OSError, subprocess.SubprocessError):
        pass
    return None


@contextmanager
def sample_gpu(directory: Path, owned_pids):
    tool = shutil.which("nvidia-smi")
    gpu = service_gpu(tool, owned_pids) if tool else None
    if not gpu:
        print("当前驱动未提供服务进程到 GPU 的映射，继续记录请求时钟。", flush=True)
        yield
        return
    stop = threading.Event()
    fields = "power.draw,clocks.current.sm,clocks.current.memory,utilization.gpu,memory.used,temperature.gpu"
    def watch():
        try:
            with (directory / "gpu-samples.csv").open("x", newline="") as f:
                writer = csv.writer(f)
                writer.writerow(["utc_ns", "power_w", "sm_mhz", "memory_mhz", "gpu_util_pct", "memory_used_mib", "temp_c"])
                while not stop.is_set():
                    try:
                        result = subprocess.run([tool, "-i", gpu, "--query-gpu=" + fields,
                                                 "--format=csv,noheader,nounits"], capture_output=True,
                                                text=True, timeout=4, check=True)
                        parts = result.stdout.strip().split(",")
                        if len(parts) == 6:
                            parsed = []
                            for part in parts:
                                try:
                                    number = float(part.strip())
                                    parsed.append(number if math.isfinite(number) else "")
                                except ValueError:
                                    parsed.append("")
                            writer.writerow([time.time_ns(), *parsed])
                            f.flush()
                    except (OSError, subprocess.SubprocessError):
                        pass
                    stop.wait(10)
        except OSError as error:
            print(f"GPU 状态采样停止 ({error.strerror})，请求计时继续。", flush=True)
    worker = threading.Thread(target=watch, name="gpu-sampling", daemon=True)
    worker.start()
    try:
        yield
    finally:
        stop.set()
        worker.join(timeout=5)
