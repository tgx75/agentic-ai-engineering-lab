"""
E1 Basic Tool Calling Agent

Execution loop:
User -> DeepSeek -> Tool -> Python -> DeepSeek -> Final Answer
"""

import argparse
import json
import logging

from common.llm_client import DeepSeekClient
from common.errors import (
    AgentError,
    MaxToolRoundsExceededError,
)
from common.logging_config import setup_logging

from experiments.e1_tool_calling.registry import (
    build_default_registry,
)
from experiments.e1_tool_calling.trace import ExecutionTrace

logger = logging.getLogger(__name__)

SYSTEM_PROMPT = """
You are a helpful AI assistant with access to Python tools.

Rules:
1. Use the available tools for numerical calculations.
2. Never invent calculation results.
3. Select the most appropriate tool for the user's request.
4. Provide valid arguments matching the tool schema.
5. Explain the result clearly after receiving tool outputs.
6. If a tool returns an error, acknowledge the error.
7. Do not claim a tool was executed if it was not.
"""


class ToolCallingAgent:

    def __init__(self, max_tool_rounds: int = 5):

        self.llm = DeepSeekClient()
        self.registry = build_default_registry()
        self.max_tool_rounds = max_tool_rounds
        self.trace = ExecutionTrace()

    def run(self, user_question: str) -> str:

        if not user_question.strip():
            raise ValueError("User question cannot be empty.")

        # run入口重置执行轨迹（每次新对话清空旧trace）
        self.trace = ExecutionTrace()

        messages = [
            {
                "role": "system",
                "content": SYSTEM_PROMPT,
            },
            {
                "role": "user",
                "content": user_question,
            },
        ]

        tool_definitions = self.registry.get_tool_definitions()

        for round_index in range(self.max_tool_rounds):

            logger.info(
                "LLM request: tool round %s",
                round_index + 1,
            )

            message = self.llm.chat_completion(
                messages=messages,
                tools=tool_definitions,
                tool_choice="auto",
            )

            # Preserve the assistant message, including tool_calls.
            messages.append(message.model_dump(exclude_none=True))

            # No more tool calls: return the final answer.
            if not message.tool_calls:
                # =========新增：正常结束保存trace + 打印摘要=========
                self.trace.save("reports/traces/e1_latest_trace.json")
                logger.info(
                    "Execution summary: %s",
                    self.trace.summary(),
                )
                return message.content or ""

            # Execute every tool requested in this response.
            for tool_call in message.tool_calls:

                tool_name = tool_call.function.name
                arguments = tool_call.function.arguments

                logger.info(
                    "Model requested tool: %s",
                    tool_name,
                )

                try:
                    result = self.registry.execute(
                        name=tool_name,
                        arguments=arguments,
                    )

                except AgentError as exc:
                    logger.warning(
                        "Tool call rejected: %s",
                        tool_name,
                    )
                    result = {
                        "success": False,
                        "tool": tool_name,
                        "error": str(exc),
                    }

                # =========新增：记录单次工具调用到trace=========
                self.trace.add(
                    tool_name=tool_name,
                    arguments=arguments,
                    result=result,
                )

                messages.append(
                    {
                        "role": "tool",
                        "tool_call_id": tool_call.id,
                        "content": json.dumps(
                            result,
                            ensure_ascii=False,
                        ),
                    }
                )

        raise MaxToolRoundsExceededError(
            f"Exceeded maximum tool rounds: {self.max_tool_rounds}"
        )


def main():

    parser = argparse.ArgumentParser(description="DeepSeek Basic Tool Calling Agent")

    parser.add_argument(
        "--question",
        type=str,
        required=True,
        help="Natural language question for the agent.",
    )

    args = parser.parse_args()

    setup_logging()

    agent = ToolCallingAgent()

    answer = agent.run(args.question)

    print("\n" + "=" * 60)
    print("AGENT FINAL ANSWER")
    print("=" * 60)
    print(answer)
    print("=" * 60)


if __name__ == "__main__":
    main()
