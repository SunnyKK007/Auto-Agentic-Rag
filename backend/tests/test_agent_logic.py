import unittest
from types import SimpleNamespace
from unittest.mock import patch

from langchain_core.documents import Document

import agent_logic


class FakeLLM:
    """Returns queued replies in order and records every prompt it receives."""

    def __init__(self, *replies):
        self.replies = list(replies)
        self.calls = []

    def invoke(self, messages):
        self.calls.append(messages)
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return SimpleNamespace(content=reply)


def answered_state(**overrides):
    state = {
        "question": "How many leave days do employees get?",
        "documents": ["Employees get 20 leave days per year."],
        "answer": "Employees get 20 leave days per year.",
        "answer_generated": True,
        "is_summarize": False,
        "used_web_search": False,
    }
    state.update(overrides)
    return state


class HallucinationCheckTests(unittest.TestCase):
    def test_grounded_answer_is_kept(self):
        fake = FakeLLM("yes")
        with patch.object(agent_logic, "llm", fake):
            result = agent_logic.check_hallucination(answered_state())

        self.assertEqual(result, {"is_grounded": True})
        self.assertEqual(len(fake.calls), 1)

    def test_ungrounded_answer_is_rejected(self):
        fake = FakeLLM("no")
        state = answered_state(answer="Employees get 20 leave days, valid for 30 days after joining.")
        with patch.object(agent_logic, "llm", fake):
            result = agent_logic.check_hallucination(state)

        self.assertFalse(result["is_grounded"])
        self.assertEqual(result["answer"], agent_logic.UNVERIFIED_ANSWER)

    def test_checker_sees_answer_without_web_search_label(self):
        fake = FakeLLM("yes")
        state = answered_state(
            answer=agent_logic.WEB_SEARCH_PREFIX + "Sundar Pichai is the CEO of Google.",
            documents=["Web Search Result:\nSundar Pichai is the CEO of Google."],
            used_web_search=True,
        )
        with patch.object(agent_logic, "llm", fake):
            agent_logic.check_hallucination(state)

        prompt = fake.calls[0][1].content
        self.assertIn("ANSWER:\nSundar Pichai is the CEO of Google.", prompt)
        self.assertNotIn(agent_logic.WEB_SEARCH_PREFIX, prompt)

    def test_skips_when_no_answer_was_generated(self):
        fake = FakeLLM()
        with patch.object(agent_logic, "llm", fake):
            result = agent_logic.check_hallucination(
                answered_state(answer="Generation failed.", answer_generated=False)
            )

        self.assertEqual(result, {"is_grounded": None})
        self.assertEqual(fake.calls, [])

    def test_skips_not_found_refusal(self):
        fake = FakeLLM()
        with patch.object(agent_logic, "llm", fake):
            result = agent_logic.check_hallucination(
                answered_state(answer=agent_logic.NOT_FOUND_ANSWER)
            )

        self.assertEqual(result, {"is_grounded": None})
        self.assertEqual(fake.calls, [])

    def test_skips_document_summaries(self):
        fake = FakeLLM()
        with patch.object(agent_logic, "llm", fake):
            result = agent_logic.check_hallucination(answered_state(is_summarize=True))

        self.assertEqual(result, {"is_grounded": None})
        self.assertEqual(fake.calls, [])

    def test_checker_error_keeps_answer(self):
        fake = FakeLLM(RuntimeError("429 quota exhausted"))
        with patch.object(agent_logic, "llm", fake):
            result = agent_logic.check_hallucination(answered_state())

        self.assertEqual(result, {"is_grounded": None})
        self.assertNotIn("answer", result)


class AgentGraphTests(unittest.TestCase):
    def fake_search(self, query, k=4, session_id="default"):
        return [(Document(page_content="Employees get 20 leave days per year."), 0.9)]

    def test_graph_runs_check_after_generation(self):
        self.assertIn("check_hallucination", agent_logic.agent_app.get_graph().nodes)

    def test_run_agent_returns_grounded_answer(self):
        # Replies in order: relevance grader, answer generation, hallucination check.
        fake = FakeLLM("yes", "Employees get 20 leave days per year.", "yes")
        with patch.object(agent_logic, "llm", fake), patch.object(
            agent_logic.vector_store, "similarity_search_with_scores", self.fake_search
        ):
            answer = agent_logic.run_agent("How many leave days?", "session-one")

        self.assertEqual(answer, "Employees get 20 leave days per year.")
        self.assertEqual(len(fake.calls), 3)

    def test_run_agent_rejects_hallucinated_answer(self):
        fake = FakeLLM("yes", "Employees get 20 leave days, plus 10 sick days.", "no")
        with patch.object(agent_logic, "llm", fake), patch.object(
            agent_logic.vector_store, "similarity_search_with_scores", self.fake_search
        ):
            answer = agent_logic.run_agent("How many leave days?", "session-one")

        self.assertEqual(answer, agent_logic.UNVERIFIED_ANSWER)


if __name__ == "__main__":
    unittest.main()
