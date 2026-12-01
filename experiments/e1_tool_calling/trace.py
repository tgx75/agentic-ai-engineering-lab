import json
from datetime import datetime, timezone
from pathlib import Path


class ExecutionTrace:

    def __init__(self):

        self.records = []

    def add(
        self,
        tool_name: str,
        arguments: str,
        result: dict,
    ):

        try:
            parsed_arguments = json.loads(arguments)
        except (json.JSONDecodeError, TypeError):
            parsed_arguments = {"raw_arguments": str(arguments)}

        record = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "tool_name": tool_name,
            "arguments": parsed_arguments,
            "success": result.get("success", False),
            "result": result,
        }

        self.records.append(record)

    def save(self, output_path: str):

        path = Path(output_path)

        path.parent.mkdir(
            parents=True,
            exist_ok=True,
        )

        with path.open(
            "w",
            encoding="utf-8",
        ) as file:

            json.dump(
                self.records,
                file,
                indent=4,
                ensure_ascii=False,
            )

    def summary(self):

        total = len(self.records)

        successful = sum(item["success"] for item in self.records)

        return {
            "total_tool_calls": total,
            "successful_calls": successful,
            "failed_calls": total - successful,
        }
