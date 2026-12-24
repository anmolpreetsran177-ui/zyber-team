from aico.memory import MemoryStore


def test_task_message_kv_and_search(memory: MemoryStore) -> None:
    task = memory.create_task(
        title="Find niches",
        description="Find 3 trending faceless YouTube niches",
        created_by="human",
        assignee="manager",
    )
    memory.add_message(
        from_agent="manager",
        to_agent="research",
        task_id=task.id,
        kind="assign",
        body="Research faceless YouTube niches",
    )
    memory.kv_set("latest_summary", "three niches with citations")
    memory.update_task(task.id, status="done", result="done with citations")

    loaded = memory.get_task(task.id)
    assert loaded is not None
    assert loaded.status == "done"
    assert memory.kv_get("latest_summary") == "three niches with citations"
    hits = memory.search("faceless")
    assert hits
    assert any("faceless" in hit["body"].lower() for hit in hits)
    counts = memory.counts()
    assert counts["tasks"] == 1
    assert counts["messages"] == 1
