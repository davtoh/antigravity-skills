#!/usr/bin/env python3
"""What the user wrote outside a normal prompt in a Claude Code session.

Two places: a message typed while the agent works (an ``attachment`` record of type ``queued_command``) and a free-text answer
to a question. Every access is defensive, because the log format is not a stable API.
"""

from typing import Any


def queued_prompt(rec: dict[str, Any]) -> dict[str, Any] | None:
    """The record as an ordinary user record when a person typed it; None for notifications and everything else."""
    att = rec.get("attachment")
    if not isinstance(att, dict) or att.get("type") != "queued_command" or att.get("commandMode") != "prompt":
        return None
    origin, prompt = att.get("origin"), att.get("prompt")
    if not isinstance(origin, dict) or origin.get("kind") != "human" or not isinstance(prompt, (str, list)):
        return None
    return {**rec, "type": "user", "message": {"content": prompt}}


def _labels(question: Any) -> set[str]:
    options = question.get("options") if isinstance(question, dict) else None
    return {str(o.get("label")) for o in options if isinstance(o, dict)} if isinstance(options, list) else set()


def _without_labels(answer: str, labels: set[str]) -> str:
    """The parts of a multiple-choice answer (joined with ", ") that are not options; a label may hold a comma itself."""
    for label in sorted(labels, key=len, reverse=True):
        answer = f", {answer}, ".replace(f", {label}, ", ", ").strip(", ")
    return answer


def free_answers(tool_result: Any) -> list[str]:
    """Answers the user typed. A chosen option is the agent's wording ("No"), so it says nothing about a complaint."""
    answers = tool_result.get("answers") if isinstance(tool_result, dict) else None
    if not isinstance(answers, dict):
        return []
    questions = tool_result.get("questions")
    by_text = {str(q.get("question")): q for q in questions if isinstance(q, dict)} if isinstance(questions, list) else {}
    typed = []
    for text, answer in answers.items():
        if not isinstance(answer, str):
            continue
        question = by_text.get(str(text), {})
        labels = _labels(question)
        rest = _without_labels(answer, labels) if question.get("multiSelect") is True else ("" if answer in labels else answer)
        if rest.strip():
            typed.append(rest.strip())
    return typed
