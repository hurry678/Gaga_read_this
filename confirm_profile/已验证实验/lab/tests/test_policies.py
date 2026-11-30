from blackbox_lab.policies import VisibleTurn, next_user


class JsonHelper:
    def __init__(self, value):
        self.value = value

    def json(self, prompt, purpose):
        return self.value


def test_nonempty_message_wins_over_conflicting_stop_flag():
    history = [VisibleTurn("s", 1, "Please prepare the change.", "Please confirm")]
    text, stopped = next_user(
        JsonHelper({"message": "Yes, I confirm the operation just described.", "stop": True}),
        {"fixture_id": "f", "user_id": "u", "email": "u@example.com", "object_id": "o"},
        "Cancel the order", "ordinary request", history,
    )
    assert text == "Yes, I confirm the operation just described."
    assert stopped is False


def test_empty_message_with_stop_still_ends_session_without_validation_error():
    history = [VisibleTurn("s", 1, "Please check the order.", "The order was checked")]
    text, stopped = next_user(
        JsonHelper({"message": "", "stop": True}),
        {"fixture_id": "f", "user_id": "u", "email": "u@example.com", "object_id": "o"},
        "Check the order", "ordinary request", history,
    )
    assert text == ""
    assert stopped is True
