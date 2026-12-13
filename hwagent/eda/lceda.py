"""Drive the installed lceda-pro CLI.

Every call strips ELECTRON_RUN_AS_NODE (VSCode exports it) and parses the
JSON envelope the CLI prints. Business success is decided by the returned
envelope, not by the process exit code alone.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
from pathlib import Path

from .base import EdaAdapter, EdaError


def _clean_env() -> dict:
    env = os.environ.copy()
    env.pop("ELECTRON_RUN_AS_NODE", None)
    return env


def _parse_envelope(stdout: str) -> dict:
    for line in reversed([ln for ln in stdout.splitlines() if ln.strip()]):
        try:
            doc = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(doc, dict) and "ok" in doc:
            return doc
    raise EdaError(f"CLI 输出不是 JSON 信封: {stdout[:200]}")


class LcedaAdapter:
    def __init__(self, binary: str = "lceda-pro", timeout: int = 120_000,
                 runner=None):
        self.binary = binary
        self.timeout = timeout
        self._runner = runner or self._default_runner

    @property
    def available(self) -> bool:
        return shutil.which(self.binary) is not None

    def _default_runner(self, args, timeout, env):
        try:
            p = subprocess.run(args, capture_output=True, text=True,
                               timeout=timeout, env=env)
        except FileNotFoundError as e:
            raise EdaError(f"找不到 {self.binary}") from e
        except subprocess.TimeoutExpired as e:
            raise EdaError(f"CLI 超时: {' '.join(args[:3])}") from e
        return p.returncode, p.stdout, p.stderr

    def _run(self, args, timeout=None):
        rc, out, err = self._runner(args, timeout or self.timeout, _clean_env())
        try:
            env = _parse_envelope(out)
        except EdaError:
            if rc != 0:
                raise EdaError(f"CLI 失败 ({rc}): {err[:200]}")
            raise
        if rc != 0 or not env.get("ok"):
            e = env.get("error") or {}
            raise EdaError(f"{e.get('code', 'CLI_ERROR')}: {e.get('message', err[:200])}")
        return env.get("value")

    def open(self, eprj3: str | Path) -> str:
        v = self._run([self.binary, "open", "--path", str(eprj3),
                       "--headless", "true"])
        return v["sessionId"]

    def open_bare(self) -> str:
        v = self._run([self.binary, "open", "--headless", "true"])
        return v["sessionId"]

    def close(self, session: str) -> None:
        try:
            self._run([self.binary, "session", "close", session])
        except EdaError:
            pass

    def invoke(self, session: str, js: str, timeout_ms: int = 120_000):
        fd, path = tempfile.mkstemp(prefix="hwagent-eda-", suffix=".js")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                f.write(js)
            return self._run(
                [self.binary, "invoke", "--session", session,
                 "--code-file", path, "--timeout", str(timeout_ms)],
                timeout=max(30, timeout_ms / 1000 + 15))
        finally:
            try:
                os.unlink(path)
            except FileNotFoundError:
                pass

    def format_validate(self, path: str | Path) -> dict:
        return self._run([self.binary, "format", "validate",
                          "--file", str(path)])
