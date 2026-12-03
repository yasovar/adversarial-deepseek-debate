from __future__ import annotations

import os
import pathlib
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass


@dataclass
class ExecResult:
    exit_code: int
    timed_out: bool
    duration: float
    output: str


def _quote_profile_path(path: str) -> str:
    return path.replace("\\", "\\\\").replace('"', '\\"')


class PythonSandbox:
    """Small, best-effort sandboxed Python runner for model experiments.

    Defenses:
    - macOS sandbox-exec with network denied
    - home directory reads denied (except the Python base installation)
    - writes limited to a fresh temporary directory
    - CPU, address-space, file-size and open-file limits
    - hard wall-clock timeout
    - empty-ish environment, no API key
    """

    def __init__(
        self,
        *,
        timeout: int = 5,
        memory_mb: int = 256,
        output_chars: int = 4000,
        script_chars: int = 6000,
    ) -> None:
        self.timeout = timeout
        self.memory_mb = memory_mb
        self.output_chars = output_chars
        self.script_chars = script_chars
        self.home = str(pathlib.Path.home())
        self.base_prefix = str(pathlib.Path(sys.base_prefix))
        self.exec_python = str(pathlib.Path(self.base_prefix) / "bin" / "python3")
        if not os.path.exists(self.exec_python):
            self.exec_python = sys.executable
        self.sandbox_exec = shutil.which("sandbox-exec") or "/usr/bin/sandbox-exec"
        self.temp_root = "/private/tmp" if os.path.isdir("/private/tmp") else None
        self.sandbox_available = os.path.exists(self.sandbox_exec)

    def _profile(self, workdir: str) -> str:
        home = _quote_profile_path(self.home)
        base = _quote_profile_path(self.base_prefix)
        work = _quote_profile_path(workdir)
        base_bin = _quote_profile_path(str(pathlib.Path(self.base_prefix) / "bin"))
        return f"""(version 1)
(allow default)
(deny network*)
(deny file-read* (subpath "{home}"))
(allow file-read* (subpath "{base}"))
(deny file-write*)
(allow file-write* (subpath "{work}") (subpath "/dev"))
(deny process-exec)
(allow process-exec (subpath "{base_bin}"))
"""

    def _wrapper_code(self) -> str:
        cpu = max(1, int(self.timeout))
        memory = self.memory_mb * 1024 * 1024
        return (
            "import os, resource, sys\n"
            "try:\n"
            f"    resource.setrlimit(resource.RLIMIT_CPU, ({cpu}, {cpu + 1}))\n"
            "except Exception: pass\n"
            "try:\n"
            f"    resource.setrlimit(resource.RLIMIT_AS, ({memory}, {memory}))\n"
            "except Exception: pass\n"
            "try:\n"
            "    resource.setrlimit(resource.RLIMIT_FSIZE, (1000000, 1000000))\n"
            "except Exception: pass\n"
            "try:\n"
            "    resource.setrlimit(resource.RLIMIT_NOFILE, (64, 64))\n"
            "except Exception: pass\n"
            "os.execv(sys.argv[1], [sys.argv[1], '-I', '-B', sys.argv[2]])\n"
        )

    def run(self, code: str) -> ExecResult:
        if not code.strip():
            return ExecResult(1, False, 0.0, "ERROR: empty script")
        if len(code) > self.script_chars:
            return ExecResult(
                1,
                False,
                0.0,
                f"ERROR: script is {len(code)} chars; limit is {self.script_chars}",
            )
        if not self.sandbox_available:
            return ExecResult(
                1,
                False,
                0.0,
                "ERROR: sandbox-exec is not available; refusing to run untrusted code",
            )

        workdir = tempfile.mkdtemp(prefix="deepseek-exec-", dir=self.temp_root)
        script_path = pathlib.Path(workdir) / "script.py"
        script_path.write_text(code, encoding="utf-8")
        profile = self._profile(workdir)
        command = [
            self.sandbox_exec,
            "-p",
            profile,
            self.exec_python,
            "-I",
            "-B",
            "-c",
            self._wrapper_code(),
            self.exec_python,
            str(script_path),
        ]
        env = {
            "PATH": "/usr/bin:/bin",
            "HOME": workdir,
            "TMPDIR": workdir,
            "LANG": "C.UTF-8",
            "PYTHONNOUSERSITE": "1",
            "PYTHONDONTWRITEBYTECODE": "1",
        }
        started = time.monotonic()
        timed_out = False
        try:
            process = subprocess.Popen(
                command,
                cwd=workdir,
                env=env,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                errors="replace",
                start_new_session=True,
            )
            try:
                stdout, stderr = process.communicate(timeout=self.timeout)
            except subprocess.TimeoutExpired:
                timed_out = True
                try:
                    os.killpg(os.getpgid(process.pid), signal.SIGKILL)
                except (ProcessLookupError, PermissionError):
                    process.kill()
                stdout, stderr = process.communicate()
            exit_code = process.returncode
        except Exception as exc:
            return ExecResult(
                1,
                False,
                time.monotonic() - started,
                f"ERROR: could not start sandbox: {type(exc).__name__}: {exc}",
            )
        finally:
            shutil.rmtree(workdir, ignore_errors=True)

        duration = time.monotonic() - started
        parts = [
            f"exit: {exit_code}",
            f"timed_out: {str(timed_out).lower()}",
            f"duration: {duration:.2f}s",
            "",
            "--- stdout ---",
            stdout.rstrip(),
            "",
            "--- stderr ---",
            stderr.rstrip(),
        ]
        output = "\n".join(parts).strip()
        if len(output) > self.output_chars:
            output = output[: self.output_chars] + "\n...[output truncated]"
        return ExecResult(exit_code, timed_out, duration, output)
