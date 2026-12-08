"""Developer CLI for a single application-owned local assistant session."""
import argparse
import asyncio
from datetime import date
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
from app.ai.query_contracts import Context, Question
from app.services.assistant_service import AssistantService


async def main(args):
    context = Context()
    async with AssistantService() as service:
        if args.warm_up:
            print(json.dumps(await service.warm_up()), file=sys.stderr)
        while True:
            try:
                question = input("Question> ").strip() if args.interactive else args.question
            except EOFError:
                return
            if args.interactive and question in {"/quit", "/exit"}:
                return
            if not question:
                continue
            answer = await service.ask(Question(question=question,selected_project_id=args.project,
                selected_milestone_id=args.milestone,review_date=args.review_date,
                risk_window_days=args.risk_window_days,context=context))
            if args.json:
                print(answer.model_dump_json(indent=2,exclude=set() if args.trace else {"trace"}))
            else:
                print(answer.answer_status, answer.answer_text, sep="\n")
                for e in answer.citations:
                    print(f"[{e.label}] {e.source.source_filename}, {e.source.source_type} {e.source.ordinal}")
                if args.trace:
                    print(json.dumps([t.model_dump(mode="json") for t in answer.trace],indent=2))
            if answer.answer_status in {"ANSWERED","PARTIAL","INSUFFICIENT_EVIDENCE"} and answer.resolved_context.previous_intent:
                context = answer.resolved_context
            if not args.interactive:
                return


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    mode = p.add_mutually_exclusive_group(required=True)
    mode.add_argument("question",nargs="?")
    mode.add_argument("--interactive",action="store_true")
    p.add_argument("--project")
    p.add_argument("--milestone")
    p.add_argument("--review-date",type=date.fromisoformat)
    p.add_argument("--risk-window-days",type=int)
    p.add_argument("--json",action="store_true")
    p.add_argument("--trace",action="store_true")
    p.add_argument("--warm-up",action="store_true")
    asyncio.run(main(p.parse_args()))
