"""CLI: python -m aico <command>."""

from __future__ import annotations

import argparse
import json
import sys

from aico.config import load_settings
from aico.demo import run_demo
from aico.logutil import setup_logging
from aico.memory import MemoryStore
from aico.orchestrator import Company
from aico.scheduler import add_schedule, ensure_default_schedule, tick
from aico.security import ValidationError, validate_goal
from aico.telegram_bot import TelegramBot, poll_once, poll_window, run_polling


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="aico", description="Zyber Team control CLI")
    sub = parser.add_subparsers(dest="command", required=True)

    demo = sub.add_parser("demo", help="Run the Manager pipeline and print the message log")
    demo.add_argument("goal", nargs="+", help="Goal text")

    goal = sub.add_parser("goal", help="Run one goal")
    goal.add_argument("goal", nargs="+")

    sub.add_parser("status", help="Print memory counts")
    sub.add_parser("tasks", help="List recent tasks")

    mem = sub.add_parser("memory", help="Search shared memory")
    mem.add_argument("query", nargs="*", default=[])

    sub.add_parser("telegram", help="Long-poll Telegram (needs a always-on machine)")
    sub.add_parser("poll-telegram", help="Process pending Telegram updates once")
    window = sub.add_parser("poll-window", help="Long-poll Telegram for a number of seconds (used by GitHub Actions)")
    window.add_argument("--seconds", type=float, default=300.0)
    sub.add_parser("schedule-tick", help="Run due scheduled goals")

    handle = sub.add_parser("handle-update", help="Handle one Telegram update JSON from stdin or --json")
    handle.add_argument("--json", dest="update_json", default="")

    sched = sub.add_parser("schedule-add", help="Add a recurring goal")
    sched.add_argument("name")
    sched.add_argument("interval_seconds", type=int)
    sched.add_argument("goal", nargs="+")

    args = parser.parse_args(argv)
    settings = load_settings()
    setup_logging(settings.log_level)

    try:
        if args.command == "demo":
            print(run_demo(" ".join(args.goal)))
            return 0
        if args.command == "goal":
            company = Company(settings)
            report = company.run_goal(validate_goal(" ".join(args.goal), settings.max_goal_chars))
            print(report.summary)
            return 0
        if args.command == "status":
            memory = MemoryStore(settings.db_path)
            print(json.dumps(memory.counts(), indent=2))
            return 0
        if args.command == "tasks":
            memory = MemoryStore(settings.db_path)
            for task in memory.list_tasks():
                print(f"#{task.id} [{task.status}] {task.assignee} {task.title}")
            return 0
        if args.command == "memory":
            memory = MemoryStore(settings.db_path)
            query = " ".join(args.query).strip()
            if not query:
                for key, value, _ts in memory.kv_list():
                    print(f"{key}: {value[:200]}")
            else:
                for hit in memory.search(query):
                    print(f"{hit['kind']} {hit['ref_id']}: {hit['body'][:240]}")
            return 0
        if args.command == "telegram":
            run_polling(Company(settings))
            return 0
        if args.command == "poll-window":
            handled = poll_window(args.seconds, Company(settings))
            print(f"handled: {handled}")
            return 0
        if args.command == "poll-telegram":
            poll_once(Company(settings))
            return 0
        if args.command == "schedule-tick":
            company = Company(settings)
            ensure_default_schedule(company.memory)
            ran = tick(company)
            print("ran: " + (", ".join(ran) if ran else "none"))
            return 0
        if args.command == "schedule-add":
            memory = MemoryStore(settings.db_path)
            add_schedule(memory, args.name, " ".join(args.goal), args.interval_seconds)
            print(f"scheduled {args.name}")
            return 0
        if args.command == "handle-update":
            raw = args.update_json or sys.stdin.read()
            update = json.loads(raw)
            company = Company(settings)
            bot = TelegramBot(company)
            bot.handle_update(update)
            return 0
    except ValidationError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        return 130
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
