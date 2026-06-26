"""Bridge to the installed Claude Code CLI. We spawn `claude` in headless
streaming-JSON mode inside a working directory and yield parsed events. This
reuses the user's existing Claude Code auth — no API key handling here.

Cross-platform: the binary is resolved via PATH + per-OS fallbacks; the process
is spawned without a shell so argument quoting is identical on Windows and Linux.
"""
import asyncio
import json
import os
import sys

try:
    from ._skills import find_claude
except ImportError:  # when imported as a top-level module (dev/standalone)
    from _skills import find_claude  # type: ignore


class ClaudeNotFound(RuntimeError):
    pass


def _base_args(stream=True):
    claude = find_claude()
    if not claude:
        raise ClaudeNotFound(
            "Claude Code CLI not found. Install it and run `claude` once to log in.")
    args = [claude, "-p", "--output-format",
            "stream-json" if stream else "text", "--verbose"]
    return args


async def run(prompt, cwd, session_id=None, autonomous=False):
    """Async-generate event dicts from a Claude Code run.

    Yields dicts: {"kind": "session", "session_id": ...},
                  {"kind": "text", "text": ...} (assistant output, incremental),
                  {"kind": "tool", "name": ..., "summary": ...},
                  {"kind": "done", "session_id": ..., "result": ...},
                  {"kind": "error", "error": ...}.
    `autonomous=True` lets grading run the skill's scripts without prompts.
    """
    try:
        args = _base_args(stream=True)
    except ClaudeNotFound as e:
        yield {"kind": "error", "error": str(e)}
        return

    if session_id:
        args += ["--resume", session_id]
    if autonomous:
        # one-click grading runs known scripts in the project dir unattended
        args += ["--permission-mode", "bypassPermissions"]
    args += [prompt]

    proc = await asyncio.create_subprocess_exec(
        *args, cwd=cwd,
        stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE,
    )

    sid = None
    try:
        assert proc.stdout is not None
        async for raw in proc.stdout:
            line = raw.decode("utf-8", "replace").strip()
            if not line:
                continue
            try:
                ev = json.loads(line)
            except json.JSONDecodeError:
                yield {"kind": "text", "text": line}
                continue

            etype = ev.get("type")
            if etype == "system" and ev.get("session_id") and sid is None:
                sid = ev["session_id"]
                yield {"kind": "session", "session_id": sid}
            elif etype == "assistant":
                for block in ev.get("message", {}).get("content", []):
                    if block.get("type") == "text" and block.get("text"):
                        yield {"kind": "text", "text": block["text"]}
                    elif block.get("type") == "tool_use":
                        yield {"kind": "tool", "name": block.get("name", "tool"),
                               "summary": _tool_summary(block)}
            elif etype == "result":
                yield {"kind": "done",
                       "session_id": ev.get("session_id", sid),
                       "result": ev.get("result", "")}
    finally:
        err = b""
        if proc.stderr is not None:
            err = await proc.stderr.read()
        rc = await proc.wait()
        if rc != 0:
            yield {"kind": "error",
                   "error": err.decode("utf-8", "replace")[:2000] or f"exit {rc}"}


def _tool_summary(block):
    name = block.get("name", "")
    inp = block.get("input", {}) or {}
    if name == "Bash":
        return inp.get("command", "")[:120]
    if name in ("Read", "Edit", "Write"):
        return os.path.basename(str(inp.get("file_path", "")))
    return ""
