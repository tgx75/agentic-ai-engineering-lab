"""Context orchestration independent of the LLM provider."""

from ..schemas.context_schema import ContextMessage, ContextMetadata, ContextSnapshot
from .context_strategy import ContextStrategy, TokenBudgetStrategy
from .token_counter import TokenCounter
from .summarizer import Summarizer


class ContextManager:
    def __init__(self, counter: TokenCounter, strategy: ContextStrategy | None = None,
                 summarizer: Summarizer | None = None):
        self.counter = counter
        self.strategy = strategy or TokenBudgetStrategy()
        self.summarizer = summarizer

    def estimate_context_tokens(self, messages, *, summary: str | None = None) -> int:
        return self.counter.count_messages(messages) + (self.counter.count_text(summary) if summary else 0)

    def select_context(self, messages, *, token_budget: int, reserved_tokens: int = 0):
        return self.strategy.select(messages, counter=self.counter, budget=token_budget,
                                     reserved_tokens=reserved_tokens)

    def truncate_context(self, messages, *, token_budget: int, reserved_tokens: int = 0):
        selected = self.select_context(messages, token_budget=token_budget, reserved_tokens=reserved_tokens)
        if messages and messages[-1].role == "user" and (not selected or selected[-1] != messages[-1]):
            raise ValueError("Current user request cannot fit within token budget")
        return selected

    def update_summary(self, conversation_id: str, messages, *, conversation_manager,
                       previous_summary: str | None = None) -> str:
        if self.summarizer is None: raise ValueError("No summarizer configured")
        summary = self.summarizer.summarize(messages, previous_summary=previous_summary)
        conversation = conversation_manager.get_conversation(conversation_id)
        if conversation is None: raise KeyError(conversation_id)
        metadata = dict(conversation.metadata)
        metadata["e3_summary"] = summary
        conversation_manager.update_conversation(conversation_id, metadata=metadata)
        return summary

    def build_context(self, conversation_id: str, messages, *, current_message: ContextMessage,
                      token_budget: int, system_messages=(), summary: str | None = None,
                      strategy: ContextStrategy | None = None, relevant_memories=()) -> ContextSnapshot:
        active_strategy = strategy or self.strategy
        system = list(system_messages)
        required_cost = self.counter.count_messages(system) + self.counter.count_message(current_message)
        summary_cost = self.counter.count_text(summary) if summary else 0
        available = token_budget - required_cost - summary_cost
        if available < 0: raise ValueError("System instructions, summary, and current request exceed token budget")
        selected_memories = []
        memory_cost = 0
        for memory in relevant_memories:
            item_cost = self.counter.count_text(memory.content) + 4
            if item_cost <= available - memory_cost:
                selected_memories.append(memory)
                memory_cost += item_cost
        available -= memory_cost
        chosen = active_strategy.select(messages, counter=self.counter, budget=available)
        combined = [*system, *chosen, current_message]
        estimated = self.counter.count_messages(combined) + summary_cost + memory_cost
        if estimated > token_budget: raise ValueError("Required context exceeds token budget")
        return ContextSnapshot(conversation_id=conversation_id, current_message=current_message,
                               summary=summary, recent_messages=[*system, *chosen],
                               relevant_memories=selected_memories,
                               estimated_tokens=estimated, token_budget=token_budget,
                               metadata=ContextMetadata(strategy=active_strategy.name,
                                   truncated=len(chosen) < len(messages),
                                   omitted_message_count=max(0, len(messages)-len(chosen)),
                                   attributes={"token_count_method": self.counter.method_name,
                                               "omitted_memory_count": len(relevant_memories) - len(selected_memories)}))

    def get_context_snapshot(self, conversation_id: str, messages, **kwargs) -> ContextSnapshot:
        return self.build_context(conversation_id, messages, **kwargs)
