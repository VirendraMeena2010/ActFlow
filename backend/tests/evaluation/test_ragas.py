"""Installed Ragas schema contracts and deterministic, explicitly injected scoring."""

from __future__ import annotations

import asyncio
from unittest.mock import AsyncMock, MagicMock

import app.evaluation.ragas as module
from app.evaluation.ragas import RagasEvaluator, evaluator


def _run(coro):
    return asyncio.run(coro)


def _approved(monkeypatch, result):
    components = dict(module._load_ragas())
    scorer = AsyncMock(return_value=result)
    components["aevaluate"] = scorer
    monkeypatch.setattr(module, "_load_ragas", lambda: components)
    return (
        RagasEvaluator(allow_provider_calls=True, llm=object(), embeddings=object()),
        scorer,
        components,
    )


class TestRagasEvaluator:
    def test_evaluator_exists(self) -> None:
        assert evaluator is not None
        assert isinstance(evaluator, RagasEvaluator)

    def test_ragas_is_available(self) -> None:
        assert RagasEvaluator().available is True

    def test_evaluate_returns_structured_result(self, monkeypatch) -> None:
        names = ("faithfulness", "answer_relevancy", "context_precision", "context_recall")
        evaluator, scorer, components = _approved(monkeypatch, {name: [0.8] for name in names})
        result = evaluator.evaluate_extraction(
            question="What should I do?",
            answer="Review the Q3 proposal",
            contexts=["Please review the Q3 proposal by Friday."],
            ground_truth="Review the Q3 proposal",
        )
        assert result == {
            "available": True,
            "reason": None,
            "metrics": {name: 0.8 for name in names},
        }
        dataset = scorer.call_args.kwargs["dataset"]
        assert isinstance(dataset, components["EvaluationDataset"])
        sample = dataset.samples[0]
        assert sample.user_input == "What should I do?"
        assert sample.response == "Review the Q3 proposal"
        assert sample.retrieved_contexts == ["Please review the Q3 proposal by Friday."]
        assert sample.reference == "Review the Q3 proposal"
        assert scorer.call_args.kwargs["llm"] is evaluator.llm
        assert scorer.call_args.kwargs["embeddings"] is evaluator.embeddings
        assert scorer.call_args.kwargs["run_config"].max_retries == 0
        assert scorer.call_args.kwargs["callbacks"] == []

    def test_evaluate_handles_missing_credentials_gracefully(self, monkeypatch) -> None:
        evaluator = RagasEvaluator()
        assert evaluator.available is True
        loader = MagicMock(side_effect=AssertionError("Default evaluation must not load providers"))
        monkeypatch.setattr(module, "_load_ragas", loader)
        result = evaluator.evaluate_extraction(
            question="What should I do?",
            answer="Review the Q3 proposal",
            contexts=["Please review the Q3 proposal by Friday."],
        )
        assert result["available"] is False and result["metrics"] == {}
        assert "disabled" in result["reason"]
        loader.assert_not_called()

    def test_async_returns_structured_result(self, monkeypatch) -> None:
        evaluator, scorer, components = _approved(
            monkeypatch, {"faithfulness": [0.9], "answer_relevancy": [0.8]}
        )
        assert evaluator.available is True
        result = _run(
            evaluator.evaluate_extraction_async(
                question="What should I do?",
                answer="Review the Q3 proposal",
                contexts=["Please review the Q3 proposal by Friday."],
            )
        )
        assert result["available"] is True and result["reason"] is None
        assert result["metrics"] == {
            "faithfulness": 0.9,
            "answer_relevancy": 0.8,
            "context_precision": None,
            "context_recall": None,
        }
        assert len(scorer.call_args.kwargs["metrics"]) == 2

    def test_async_handles_missing_credentials_gracefully(self, monkeypatch) -> None:
        evaluator = RagasEvaluator(allow_provider_calls=True, llm=object())
        assert evaluator.available is True
        loader = MagicMock(side_effect=AssertionError("Missing adapters must not load providers"))
        monkeypatch.setattr(module, "_load_ragas", loader)
        result = _run(
            evaluator.evaluate_extraction_async(
                question="What should I do?",
                answer="Review the Q3 proposal",
                contexts=["Please review the Q3 proposal by Friday."],
            )
        )
        assert result["available"] is False and result["metrics"] == {}
        assert "reason" in result
        loader.assert_not_called()

    def test_timeout_cancels_scoring_and_nonfinite_results_are_not_success(self, monkeypatch):
        evaluator, scorer, components = _approved(monkeypatch, {})
        evaluator.timeout_seconds = 0.01
        cancelled = []

        async def slow(**kwargs):
            try:
                await asyncio.sleep(10)
            finally:
                cancelled.append(True)

        components["aevaluate"] = slow
        result = _run(
            evaluator.evaluate_extraction_async(
                question="Question", answer="Answer", contexts=["Context"]
            )
        )
        assert result["available"] is False and cancelled == [True]
        components["aevaluate"] = AsyncMock(
            return_value={"faithfulness": [float("nan")], "answer_relevancy": [0.8]}
        )
        result = _run(
            evaluator.evaluate_extraction_async(
                question="Question", answer="Answer", contexts=["Context"]
            )
        )
        assert result["available"] is False and result["metrics"] == {}

    def test_invalid_or_oversized_inputs_do_not_score(self, monkeypatch):
        evaluator, scorer, components = _approved(monkeypatch, {})
        result = _run(
            evaluator.evaluate_extraction_async(
                question="Question",
                answer="Answer",
                contexts=["x" * 4001 + " Unless approval is denied."],
            )
        )
        assert result["available"] is False
        scorer.assert_not_awaited()
