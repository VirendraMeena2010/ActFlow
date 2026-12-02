"""Opt-in evaluation. Questions, answers and contexts are content, not metadata."""

from __future__ import annotations

import asyncio
import math
from typing import Any

_RAGAS_MODULE: Any = None
_RAGAS_CHECKED = False


def _load_ragas() -> Any:
    global _RAGAS_MODULE, _RAGAS_CHECKED
    if _RAGAS_CHECKED:
        return _RAGAS_MODULE
    _RAGAS_CHECKED = True
    try:
        from ragas import aevaluate
        from ragas.dataset_schema import EvaluationDataset, SingleTurnSample
        from ragas.metrics import AnswerRelevancy, ContextPrecision, ContextRecall, Faithfulness
        from ragas.run_config import RunConfig

        _RAGAS_MODULE = {
            "aevaluate": aevaluate,
            "EvaluationSample": SingleTurnSample,
            "EvaluationDataset": EvaluationDataset,
            "RunConfig": RunConfig,
            "faithfulness": Faithfulness,
            "answer_relevancy": AnswerRelevancy,
            "context_precision": ContextPrecision,
            "context_recall": ContextRecall,
        }
    except Exception:
        _RAGAS_MODULE = None
    return _RAGAS_MODULE


def _ragas_available() -> bool:
    return _load_ragas() is not None


def _score_dict(result: Any) -> dict[str, float | None]:
    scores: dict[str, float | None] = {}
    for name in ("faithfulness", "answer_relevancy", "context_precision", "context_recall"):
        value = None
        try:
            candidate = float(result[name][0])
            if math.isfinite(candidate) and 0 <= candidate <= 1:
                value = candidate
        except (KeyError, IndexError, TypeError, ValueError):
            pass
        scores[name] = value
    return scores


class RagasEvaluator:
    """No SDK/provider construction at import and no default provider evaluation.

    The caller must explicitly authorize content delivery and supply both model
    and embedding adapters. This wrapper never discovers credentials or clients.
    """

    def __init__(
        self,
        *,
        allow_provider_calls: bool = False,
        llm: Any = None,
        embeddings: Any = None,
        timeout_seconds: float = 30.0,
    ) -> None:
        if (
            type(timeout_seconds) not in {int, float}
            or not math.isfinite(timeout_seconds)
            or not 0 < timeout_seconds <= 60
        ):
            raise ValueError("Invalid evaluation deadline.")
        self.allow_provider_calls = allow_provider_calls
        self.llm = llm
        self.embeddings = embeddings
        self.timeout_seconds = timeout_seconds

    @property
    def available(self) -> bool:
        """Importability only, not evidence of provider configuration or scoring."""
        return _ragas_available()

    @staticmethod
    def _unavailable(reason: str) -> dict[str, Any]:
        return {"available": False, "reason": reason, "metrics": {}}

    def evaluate_extraction(
        self, *, question: str, answer: str, contexts: list[str], ground_truth: str | None = None
    ) -> dict[str, Any]:
        try:
            asyncio.get_running_loop()
        except RuntimeError:
            return asyncio.run(
                self.evaluate_extraction_async(
                    question=question, answer=answer, contexts=contexts, ground_truth=ground_truth
                )
            )
        return self._unavailable("Use asynchronous evaluation inside an event loop.")

    async def evaluate_extraction_async(
        self, *, question: str, answer: str, contexts: list[str], ground_truth: str | None = None
    ) -> dict[str, Any]:
        if self.allow_provider_calls is not True or self.llm is None or self.embeddings is None:
            return self._unavailable(
                "Provider evaluation is disabled or explicit approved adapters are missing."
            )
        if (
            not isinstance(question, str)
            or not question.strip()
            or len(question) > 4000
            or not isinstance(answer, str)
            or not answer.strip()
            or len(answer) > 16000
            or not isinstance(contexts, list)
            or not 1 <= len(contexts) <= 20
            or any(
                not isinstance(item, str) or not item.strip() or len(item) > 4000
                for item in contexts
            )
            or sum(len(item) for item in contexts) > 24000
            or (
                ground_truth is not None
                and (not isinstance(ground_truth, str) or len(ground_truth) > 16000)
            )
        ):
            return self._unavailable("Evaluation input exceeds its content bounds or is invalid.")
        ragas = _load_ragas()
        if ragas is None:
            return self._unavailable("Ragas is unavailable.")
        names = ["faithfulness", "answer_relevancy"]
        if ground_truth is not None:
            names.extend(["context_precision", "context_recall"])
        try:
            sample = ragas["EvaluationSample"](
                user_input=question,
                response=answer,
                retrieved_contexts=list(contexts),
                reference=ground_truth,
            )
            dataset = ragas["EvaluationDataset"](samples=[sample])
            # Fresh metric instances prevent cross-request adapter state reuse.
            metrics = [ragas[name]() for name in names]
            async with asyncio.timeout(self.timeout_seconds):
                result = await ragas["aevaluate"](
                    dataset=dataset,
                    metrics=metrics,
                    llm=self.llm,
                    embeddings=self.embeddings,
                    run_config=ragas["RunConfig"](
                        timeout=self.timeout_seconds, max_workers=1, max_retries=0
                    ),
                    callbacks=[],
                    show_progress=False,
                    raise_exceptions=True,
                )
            scores = _score_dict(result)
            if any(scores[name] is None for name in names):
                return self._unavailable("Evaluation returned missing or invalid metric scores.")
            return {"available": True, "reason": None, "metrics": scores}
        except Exception as exc:
            return self._unavailable("Evaluation failed: " + type(exc).__name__)


evaluator = RagasEvaluator()
