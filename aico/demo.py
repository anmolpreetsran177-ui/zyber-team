"""End-to-end demo of Manager pipeline message passing."""

from __future__ import annotations

from aico.orchestrator import Company, RunReport


def format_report(report: RunReport) -> str:
    lines = [
        "=== ZYBER TEAM DEMO ===",
        f"Goal task #{report.goal_task.id}: {report.goal_task.description}",
        f"Provider path recorded in logs. Status: {report.goal_task.status}",
        "",
        "--- Message log ---",
    ]
    for message in report.messages:
        if message.task_id not in {report.goal_task.id, *[c.id for c in report.children]} and message.kind != "goal":
            # Still show company-wide messages from this run by filtering later if needed.
            pass
        lines.append(
            f"[{message.id}] {message.from_agent} -> {message.to_agent} ({message.kind}) task={message.task_id}"
        )
        body = message.body.strip().replace("\n", "\n    ")
        lines.append(f"    {body[:1200]}")
    lines.append("")
    lines.append("--- Subtasks ---")
    for child in report.children:
        lines.append(f"#{child.id} assignee={child.assignee} status={child.status}")
    lines.append("")
    lines.append("--- Manager summary ---")
    lines.append(report.summary.strip())
    lines.append("=== END DEMO ===")
    return "\n".join(lines)


def run_demo(goal: str, company: Company | None = None) -> str:
    company = company or Company()
    report = company.run_goal(goal, created_by="human")
    # Keep only messages that belong to this goal tree.
    ids = {report.goal_task.id, *[c.id for c in report.children]}
    report.messages = [m for m in company.memory.list_messages(limit=300) if m.task_id in ids]
    return format_report(report)
