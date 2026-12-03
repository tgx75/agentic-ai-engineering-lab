import pytest

from experiments.e3_state_memory.context.token_counter import ApproximateTokenCounter
from experiments.e3_state_memory.schemas.context_schema import ContextMessage, ContextSnapshot
from experiments.e3_state_memory.schemas.message_schema import Message


def test_approximate_counter_empty_english_chinese_and_mixed():
    counter = ApproximateTokenCounter()
    assert counter.method_name == "approximate_character_heuristic"
    assert counter.count_text("") == 0
    assert counter.count_text("hello world") > 0
    assert counter.count_text("你好世界") == 4
    assert counter.count_text("hello 世界") > counter.count_text("hello")


def test_message_tool_and_many_message_counts():
    counter = ApproximateTokenCounter()
    message = Message(conversation_id="c", sequence_no=0, role="tool", content="42")
    context_message = ContextMessage(role="tool", content="42", metadata={"tool_call_id": "call_1"})
    assert counter.count_message(message) > counter.count_text("42")
    assert counter.count_message(context_message) > 0
    tool_call = ContextMessage(role="assistant", content="", metadata={
        "tool_calls": [{"id": "c1", "function": {"name": "calculate_sum", "arguments": "{\"values\":[100,200]}"}}]
    })
    assert counter.count_message(tool_call) > counter.count_message(ContextMessage(role="assistant", content=""))
    assert counter.count_messages([message, context_message]) == counter.count_message(message) + counter.count_message(context_message)
    assert counter.count_context(ContextSnapshot(conversation_id="c", token_budget=100,
             recent_messages=[context_message])) > 0
    with pytest.raises(TypeError): counter.count_text(42)
    with pytest.raises(TypeError): counter.count_context("no")


def test_long_content_count_is_deterministic():
    counter = ApproximateTokenCounter(); text = "数据 analysis " * 10000
    assert counter.count_text(text) == counter.count_text(text)
