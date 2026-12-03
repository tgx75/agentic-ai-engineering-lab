"""Injectable summary generation boundary."""

from typing import Protocol, Sequence

from ..schemas.context_schema import ContextMessage


class SummaryError(RuntimeError):
    """Summary generation failed."""


class Summarizer(Protocol):
    def summarize(self, messages: Sequence[ContextMessage], *, previous_summary: str | None = None) -> str: ...


class LLMSummarizer:
    """Adapter for the existing OpenAI-compatible chat_completion client."""
    def __init__(self, llm_client):
        self.llm_client = llm_client

    def summarize(self, messages: Sequence[ContextMessage], *, previous_summary: str | None = None) -> str:
        transcript = "\n".join(f"{m.role}: {m.content}" for m in messages)
        prompt = "Summarize durable facts and decisions from this conversation concisely. Do not invent details."
        if previous_summary:
            prompt += f"\nExisting summary:\n{previous_summary}"
        try:
            response = self.llm_client.chat_completion([
                {"role": "system", "content": prompt},
                {"role": "user", "content": transcript},
            ], temperature=0.0)
            summary = getattr(response, "content", None)
            if not isinstance(summary, str) or not summary.strip():
                raise SummaryError("Summarizer returned empty content")
            return summary.strip()
        except SummaryError:
            raise
        except Exception as exc:
            raise SummaryError("Summary generation failed") from exc
