"""Local search with a simulated user identity for development."""

import argparse
import json
from dataclasses import asdict

from acadence_rag.answers import AnswerError, answer
from acadence_rag.config import load_local_config
from acadence_rag.context import DEFAULT_TOKEN_BUDGET, build_context

from .service import search


def main() -> None:
    load_local_config()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("question")
    parser.add_argument("--user-id", type=int, required=True)
    parser.add_argument("--offering-id", type=int, required=True)
    parser.add_argument("--top-k", type=int, default=argparse.SUPPRESS)
    parser.add_argument("--candidate-k", type=int)
    parser.add_argument("--no-rerank", dest="rerank", action="store_false")
    parser.add_argument("--min-similarity", type=float, default=argparse.SUPPRESS)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--answer",
        action="store_true",
        help="Send question and selected passages to the configured LLM (default Groq) for a cited answer",
    )
    mode.add_argument(
        "--context", action="store_true", help="Print the LLM user message"
    )
    parser.add_argument("--token-budget", type=int, default=DEFAULT_TOKEN_BUDGET)
    args = parser.parse_args()
    show_context = vars(args).pop("context")
    show_answer = vars(args).pop("answer")
    budget = vars(args).pop("token_budget")
    try:
        hits = search(**vars(args))
        if show_context or show_answer:
            context = build_context(args.question, hits, token_budget=budget)
            print(
                context.content
                if show_context
                else json.dumps(answer(context), indent=2)
            )
            return
    except (ValueError, AnswerError) as exc:
        parser.error(str(exc))
    print(json.dumps([asdict(hit) for hit in hits], indent=2))


if __name__ == "__main__":
    main()
