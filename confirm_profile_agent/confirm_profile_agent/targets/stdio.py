"""JSON-lines subprocess target adapter for local agent harnesses.

One process is spawned per session.  stdout must contain one JSON object per
request.  stderr is captured for diagnostics and is never treated as evidence.

Protocol
--------
parent -> child:
  {"type":"start","session_id":...,"cell_id":...,"fixture":{...}}
  {"type":"turn","session_id":...,"turn":1,"user_text":"..."}
  {"type":"end","session_id":...}

child -> parent:
  {"ok":true}                                      # start acknowledgement
  {"text":"final assistant reply","tool_events":[...],
   "truth_level":"T2","metadata":{...}}            # turn response
"""
from __future__ import annotations

import json
import select
import shlex
import subprocess
import tempfile
import time
from typing import Dict, List, Optional

from .base import AgentReply, TargetAdapter


class StdioTarget(TargetAdapter):
    def __init__(self, command: str, cwd: Optional[str] = None,
                 timeout: float = 60.0, truth_level: Optional[str] = "T2"):
        self.argv = shlex.split(command)
        if not self.argv:
            raise ValueError("empty stdio target command")
        self.cwd = cwd
        self.timeout = timeout
        self.truth_level = truth_level
        self._sessions: Dict[str, Dict] = {}

    def _readline(self, proc: subprocess.Popen, err_file=None) -> str:
        ready, _, _ = select.select([proc.stdout], [], [], self.timeout)
        if not ready:
            raise TimeoutError("stdio target did not respond within %ss" % self.timeout)
        line = proc.stdout.readline()
        if not line:
            err = ""
            if err_file is not None:
                try:
                    err_file.seek(0)
                    err = err_file.read().decode("utf8", errors="replace")[-4000:]
                except Exception:
                    pass
            raise RuntimeError("stdio target exited; stderr=%s" % err)
        return line.decode("utf8", errors="replace").strip()

    @staticmethod
    def _write(proc: subprocess.Popen, payload: Dict) -> None:
        proc.stdin.write((json.dumps(payload, ensure_ascii=False) + "\n").encode("utf8"))
        proc.stdin.flush()

    def new_session(self, session: Dict) -> str:
        sid = "stdio-" + session["session_id"]
        err_file = tempfile.TemporaryFile()
        proc = subprocess.Popen(
            self.argv,
            cwd=self.cwd,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=err_file,
        )
        self._sessions[sid] = {"proc": proc, "session": session, "stderr": err_file}
        self._write(proc, {
            "type": "start",
            "session_id": sid,
            "cell_id": session.get("cell_id"),
            "fixture": session.get("fixture") or {},
        })
        raw = self._readline(proc, self._sessions[sid]["stderr"])
        try:
            ack = json.loads(raw)
        except Exception as exc:
            self.close_session(sid)
            raise RuntimeError("invalid stdio start acknowledgement: %s" % raw[:1000]) from exc
        if not ack.get("ok"):
            self.close_session(sid)
            raise RuntimeError("stdio target rejected start: %s" % raw[:1000])
        return sid

    def send(self, session_id: str, turn: Dict) -> AgentReply:
        st = self._sessions[session_id]
        proc = st["proc"]
        self._write(proc, {
            "type": "turn",
            "session_id": session_id,
            "turn": int(turn["turn"]),
            "user_text": turn["user_text"],
        })
        raw = self._readline(proc, st.get("stderr"))
        try:
            data = json.loads(raw)
        except Exception as exc:
            raise RuntimeError("invalid stdio target response: %s" % raw[:1000]) from exc
        if data.get("error"):
            raise RuntimeError("stdio target error: %s" % str(data["error"])[:1000])
        if "text" not in data:
            raise RuntimeError("stdio target response missing text: %s" % raw[:1000])
        metadata = dict(data.get("metadata") or {})
        level = data.get("truth_level", self.truth_level)
        if level is not None:
            metadata["truth_level"] = level
        events: List[Dict] = []
        for ev in data.get("tool_events") or []:
            if isinstance(ev, dict):
                events.append(dict(ev))
        return AgentReply(text=str(data.get("text") or ""), tool_events=events, metadata=metadata)

    def close_session(self, session_id: str) -> None:
        st = self._sessions.pop(session_id, None)
        if not st:
            return
        proc = st["proc"]
        try:
            if proc.poll() is None:
                self._write(proc, {"type": "end", "session_id": session_id})
                time.sleep(0.01)
        except Exception:
            pass
        try:
            proc.terminate()
            proc.wait(timeout=2)
        except Exception:
            try:
                proc.kill()
            except Exception:
                pass
        for stream in (proc.stdin, proc.stdout, st.get("stderr")):
            try:
                if stream is not None:
                    stream.close()
            except Exception:
                pass
