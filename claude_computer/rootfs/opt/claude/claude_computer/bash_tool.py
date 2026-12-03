"""A persistent, unprivileged bash session for the `bash_20250124` tool."""

from __future__ import annotations

import asyncio
import os
import pwd
import secrets
from pathlib import Path

OUTPUT_LIMIT = 20_000
DEFAULT_TIMEOUT = 180


class BashSession:
    def __init__(self, *, user: str, home: Path, display: str) -> None:
        self.user = user
        self.home = home
        self.display = display
        self._process: asyncio.subprocess.Process | None = None
        self._lock = asyncio.Lock()

    def _command(self) -> list[str]:
        shell = ["bash", "--noprofile", "--norc"]
        if self.user and os.geteuid() == 0:
            try:
                pwd.getpwnam(self.user)
            except KeyError:
                return shell
            return ["runuser", "-u", self.user, "--", *shell]
        return shell

    def _env(self) -> dict[str, str]:
        return {
            "HOME": str(self.home),
            "USER": self.user or "claude",
            "LOGNAME": self.user or "claude",
            "DISPLAY": self.display,
            "PATH": "/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin",
            "LANG": os.environ.get("LANG", "C.UTF-8"),
            "TERM": "dumb",
            "PAGER": "cat",
            "GIT_PAGER": "cat",
        }

    async def start(self) -> None:
        self.home.mkdir(parents=True, exist_ok=True)
        self._process = await asyncio.create_subprocess_exec(
            *self._command(),
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.STDOUT,
            env=self._env(),
            cwd=str(self.home),
            start_new_session=True,
        )

    async def close(self) -> None:
        process, self._process = self._process, None
        if process and process.returncode is None:
            try:
                os.killpg(process.pid, 9)
            except (ProcessLookupError, PermissionError):
                try:
                    process.kill()
                except ProcessLookupError:
                    pass
            try:
                await asyncio.wait_for(process.wait(), 5)
            except asyncio.TimeoutError:
                pass

    async def restart(self) -> None:
        await self.close()
        await self.start()

    @staticmethod
    def _cut(text: str) -> str:
        if len(text) <= OUTPUT_LIMIT:
            return text
        head, tail = text[:15_000], text[-5_000:]
        return f"{head}\n\n[… {len(text) - 20_000} characters omitted …]\n\n{tail}"

    async def run(self, command: str, timeout: float = DEFAULT_TIMEOUT) -> tuple[str, bool]:
        """Run one command. Returns (output, is_error)."""
        async with self._lock:
            if self._process is None or self._process.returncode is not None:
                await self.start()
            assert self._process and self._process.stdin and self._process.stdout
            marker = f"__CC_DONE_{secrets.token_hex(6)}__"
            # stdin comes from /dev/null so a command that reads input cannot swallow the marker line
            script = f"{{\n{command}\n}} < /dev/null\nprintf '\\n{marker}%s\\n' \"$?\"\n"
            self._process.stdin.write(script.encode())
            await self._process.stdin.drain()
            chunks: list[str] = []
            size = 0
            exit_code = None
            try:
                while True:
                    line = await asyncio.wait_for(self._process.stdout.readline(), timeout=timeout)
                    if not line:
                        break
                    text = line.decode(errors="replace")
                    if text.startswith(marker):
                        exit_code = text[len(marker):].strip()
                        break
                    if size < OUTPUT_LIMIT * 4:
                        chunks.append(text)
                        size += len(text)
            except asyncio.TimeoutError:
                await self.restart()
                output = self._cut("".join(chunks))
                return (
                    f"{output}\n[The command did not finish within {int(timeout)} seconds and was stopped; "
                    "the shell was restarted. Run long jobs in the background with nohup … &.]",
                    True,
                )
            output = self._cut("".join(chunks)).rstrip("\n")
            if exit_code is None:
                await self.restart()
                return (output + "\n[The shell exited and was restarted.]").strip(), True
            if exit_code not in ("0", ""):
                return (output + f"\n[exit code {exit_code}]").strip(), False
            return output or "(no output)", False
