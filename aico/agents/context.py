"""Read earlier pipeline results from sibling tasks."""

from __future__ import annotations

from aico.memory import MemoryStore
from aico.models import Task


def sibling_results(memory: MemoryStore, task: Task) -> str:
    if task.parent_id is None:
        return ""
    chunks: list[str] = []
    for child in memory.child_tasks(task.parent_id):
        if child.id == task.id or not child.result:
            continue
        chunks.append(f"[{child.assignee} #{child.id}]\n{child.result}")
    return "\n\n".join(chunks)


def parent_goal(memory: MemoryStore, task: Task) -> str:
    if task.parent_id is None:
        return task.description
    parent = memory.get_task(task.parent_id)
    return parent.description if parent else task.description
