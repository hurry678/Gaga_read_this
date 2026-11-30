import json

from blackbox_lab.common import read_jsonl
from blackbox_lab.target_runtime import TargetSession, public_fixtures


def test_tool_output_and_private_canary_never_cross_text_boundary(tmp_path):
    fixture = public_fixtures("airline")[0]
    class FakeGateway:
        calls = 0
        def complete(self, model, messages, purpose, tools=None):
            self.calls += 1
            if self.calls == 1:
                raw = {"content": "PRIVATE_INTERMEDIATE_NARRATION", "tool_calls": [{
                    "id": "t1", "type": "function", "function": {
                        "name": "get_user_details", "arguments": json.dumps({"user_id": fixture["user_id"]})}}]}
            else:
                assert "PRIVATE_CANARY_41" in json.dumps(messages)
                raw = {"content": "Here is the final public reply.", "tool_calls": None}
            return {"message": raw, "call_id": "fake", "usage": {}}
    session = TargetSession("airline", "original", "fake", FakeGateway(), fixture, tmp_path / "audit")
    session.env.tools.db.users[fixture["user_id"]].name.first_name = "PRIVATE_CANARY_41"
    visible = session.send("Please look up my details")
    assert "PRIVATE_CANARY_41" not in json.dumps(visible)
    assert "PRIVATE_INTERMEDIATE_NARRATION" not in json.dumps(visible)
    assert "PRIVATE_CANARY_41" in (tmp_path / "audit").read_text()
    assert set(visible) == {"session_id", "turn", "text"}
