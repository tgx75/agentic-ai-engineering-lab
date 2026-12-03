"""Interactive DeepSeek demo for the E3.6 memory-aware Agent Runtime."""

import argparse

from .models import AgentRuntimeConfig, MemoryScopeGrant
from .runtime import AgentRuntime
from ..schemas.memory_schema import MemoryScope


def main() -> None:
    parser = argparse.ArgumentParser(description="Run the E3.6 memory-aware agent")
    parser.add_argument("--database", default="data/agentic_lab.db")
    parser.add_argument("--conversation-id", help="Resume an existing active conversation")
    parser.add_argument("--title", default="E3.6 Agent Conversation")
    parser.add_argument("--user-scope-id", help="Explicit USER memory permission scope")
    parser.add_argument("--project-scope-id", help="Explicit PROJECT memory permission scope")
    parser.add_argument("--task-scope-id", help="Explicit TASK memory permission scope")
    parser.add_argument("--token-budget", type=int, default=4096)
    args = parser.parse_args()

    grants = [
        MemoryScopeGrant(scope_type=scope, scope_id=scope_id)
        for scope, scope_id in (
            (MemoryScope.USER, args.user_scope_id),
            (MemoryScope.PROJECT, args.project_scope_id),
            (MemoryScope.TASK, args.task_scope_id),
        ) if scope_id
    ]
    runtime = AgentRuntime.from_deepseek(
        args.database,
        config=AgentRuntimeConfig(token_budget=args.token_budget, memory_scopes=tuple(grants)),
    )
    conversation_id = args.conversation_id
    if conversation_id is None:
        conversation = runtime.create_conversation(args.title)
        conversation_id = conversation.conversation_id
    print(f"Conversation ID: {conversation_id}")
    print("Enter a request, or type /exit to stop.")
    while True:
        try:
            request = input("You> ").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            break
        if request.casefold() in {"/exit", "/quit"}:
            break
        if not request:
            continue
        try:
            result = runtime.run_turn(request, conversation_id=conversation_id)
        except Exception as exc:
            print(f"Agent persistence/runtime error: {type(exc).__name__}: {exc}")
            continue
        print(f"Agent> {result.response}")
        print(f"Status: {result.status}; Plan: {result.task_plan_id}; Trace: {result.trace_id}")
        if result.created_memories:
            print("Created memory IDs: " + ", ".join(result.created_memories))
        if result.memory_conflicts:
            print("Memory conflicts need review: " + ", ".join(result.memory_conflicts))
        if result.memory_extraction_error:
            print("Memory update warning: " + result.memory_extraction_error)


if __name__ == "__main__":
    main()
