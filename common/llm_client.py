"""
DeepSeek LLM Client
-------------------
A reusable client for DeepSeek Chat Completions API.

Responsibilities:
1. Load credentials from environment variables.
2. Initialize the OpenAI-compatible SDK.
3. Send chat completion requests.
4. Support function/tool calling.
5. Handle API errors safely.
"""

import os
import logging
from typing import Any

from dotenv import load_dotenv
from openai import OpenAI
from openai import APIError, APIConnectionError, RateLimitError

logger = logging.getLogger(__name__)

# Load environment variables from project root
load_dotenv()


class LLMClientError(Exception):
    """Base exception for LLM client errors."""


class LLMConfigurationError(LLMClientError):
    """Raised when the LLM configuration is invalid."""


class DeepSeekClient:
    """Reusable client for the DeepSeek API."""

    def __init__(
        self,
        api_key: str | None = None,
        base_url: str | None = None,
        model: str | None = None,
        timeout: float = 60.0,
        max_retries: int = 2,
    ) -> None:

        self.api_key = api_key or os.getenv("LLM_API_KEY")
        self.base_url = (
            base_url or os.getenv("LLM_BASE_URL") or "https://api.deepseek.com"
        )
        self.model = model or os.getenv("LLM_MODEL") or "deepseek-flash"

        if not self.api_key:
            raise LLMConfigurationError(
                "LLM_API_KEY is missing. Please configure your .env file."
            )

        if not self.model:
            raise LLMConfigurationError("LLM_MODEL is missing.")

        self.client = OpenAI(
            api_key=self.api_key,
            base_url=self.base_url,
            timeout=timeout,
            max_retries=max_retries,
        )

        logger.info("DeepSeek client initialized. Model: %s", self.model)

    def chat_completion(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None = None,
        tool_choice: str = "auto",
        temperature: float = 0.0,
        max_tokens: int = 2048,
    ):
        """
        Send a Chat Completions request.

        Args:
            messages: Conversation history.
            tools: Optional function tool definitions.
            tool_choice: auto, none, or required.
            temperature: Sampling temperature.
            max_tokens: Maximum completion tokens.

        Returns:
            The first assistant message from the API.
        """

        request_args = {
            "model": self.model,
            "messages": messages,
            "temperature": temperature,
            "max_tokens": max_tokens,
            "extra_body": {"thinking": {"type": "disabled"}},
        }

        if tools:
            request_args["tools"] = tools
            request_args["tool_choice"] = tool_choice

        try:
            response = self.client.chat.completions.create(**request_args)

            return response.choices[0].message

        except RateLimitError as exc:
            logger.exception("DeepSeek API rate limit reached.")
            raise LLMClientError(
                "API rate limit reached. Check your usage and retry later."
            ) from exc

        except APIConnectionError as exc:
            logger.exception("Cannot connect to DeepSeek API.")
            raise LLMClientError(
                "Cannot connect to DeepSeek API. Check your network."
            ) from exc

        except APIError as exc:
            logger.exception("DeepSeek API request failed.")
            raise LLMClientError(f"DeepSeek API request failed: {exc}") from exc

    def test_connection(self) -> str:
        """Send a simple request to verify the API connection."""

        message = self.chat_completion(
            messages=[
                {
                    "role": "user",
                    "content": "Reply with exactly: DeepSeek API connection successful.",
                }
            ],
            temperature=0.0,
            max_tokens=100,
        )

        return message.content or ""
