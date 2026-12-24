"""Finance Bot: summarize the SQLite income and expense ledger."""

from __future__ import annotations

from datetime import datetime, timezone

from aico.agents.base import Agent
from aico.agents.context import parent_goal
from aico.models import AgentResult, Task


class FinanceAgent(Agent):
    role = "finance"
    instructions = (
        "You are the Finance Bot. Summarize ledger numbers exactly. "
        "Do not invent transactions. This is a personal record, not tax advice."
    )

    def handle(self, task: Task) -> AgentResult:
        self.bus.start(task.id, self.role)
        goal = parent_goal(self.memory, task)
        month = _month_from_goal(goal)
        summary_data = self.memory.monthly_summary(month)
        lines = [
            f"Finance summary for {month}",
            f"Income: {summary_data['income']} {summary_data['currency']}",
            f"Expense: {summary_data['expense']} {summary_data['currency']}",
            f"Net: {summary_data['net']} {summary_data['currency']}",
            "Entries:",
        ]
        if not summary_data["entries"]:
            lines.append("- No ledger entries for this month. Add them with /income or /expense.")
        for entry in summary_data["entries"][:20]:
            lines.append(
                f"- {entry['occurred_on']} {entry['kind']} {entry['amount']} {entry['currency']} "
                f"{entry['category']}: {entry['note']}"
            )
        factual = "\n".join(lines)
        summary = self.ask(
            "TASK: FINANCE_SUMMARY\n"
            f"GOAL: {goal}\n"
            "LEDGER:\n"
            f"{factual}\n"
            "Repeat the totals exactly and add one cautious note. Do not invent amounts."
        )
        if str(summary_data["net"]) not in summary:
            summary = factual + "\n\n" + summary
        self.memory.kv_set("latest_finance", summary)
        self.bus.complete(task.id, self.role, summary, notify="manager")
        return AgentResult(ok=True, summary=summary, data=summary_data)


def _month_from_goal(goal: str) -> str:
    for token in goal.replace("/", "-").split():
        if len(token) == 7 and token[4] == "-" and token[:4].isdigit() and token[5:].isdigit():
            return token
    now = datetime.now(timezone.utc)
    return f"{now.year:04d}-{now.month:02d}"
