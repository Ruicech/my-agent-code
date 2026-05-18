import os
import random
import time
from dataclasses import dataclass


@dataclass
class RecoveryResult:
    response: object | None
    recovered: bool
    attempts: int
    error: str | None = None


class RecoveryPolicy:
    def __init__(
        self,
        max_retries: int | None = None,
        base_delay: float | None = None,
        max_delay: float | None = None,
    ):
        self.max_retries = max_retries if max_retries is not None else int(os.getenv("AGENT_RECOVERY_MAX_RETRIES", "3"))
        self.base_delay = base_delay if base_delay is not None else float(os.getenv("AGENT_RECOVERY_BASE_DELAY", "1.0"))
        self.max_delay = max_delay if max_delay is not None else float(os.getenv("AGENT_RECOVERY_MAX_DELAY", "12.0"))

    def call_model(self, call_fn, messages: list, compressor, label: str = "agent") -> RecoveryResult:
        context_recovered = False
        last_error = None
        attempt = 0
        allowed_attempts = self.max_retries + 1

        while attempt < allowed_attempts:
            attempt += 1
            try:
                response = call_fn()
                return RecoveryResult(
                    response=response,
                    recovered=context_recovered or attempt > 1,
                    attempts=attempt,
                )
            except Exception as e:
                last_error = e
                if self._is_context_error(e):
                    compact_result = compressor.force_compact(messages)
                    if compact_result.changed:
                        context_recovered = True
                        allowed_attempts += 1
                        print(
                            f"> {label}.recovery_context_compact: "
                            f"{compact_result.compacted_messages} messages, "
                            f"{compact_result.before_chars}->{compact_result.after_chars} chars"
                        )
                        continue

                if attempt >= allowed_attempts or not self._is_retryable(e):
                    return RecoveryResult(
                        response=None,
                        recovered=context_recovered,
                        attempts=attempt,
                        error=str(e),
                    )

                delay = self._delay(attempt)
                print(f"> {label}.recovery_retry: attempt {attempt} failed: {e}; retrying in {delay:.1f}s")
                time.sleep(delay)

        return RecoveryResult(
            response=None,
            recovered=context_recovered,
            attempts=attempt,
            error=str(last_error) if last_error else "Unknown recovery failure",
        )

    def _delay(self, attempt: int) -> float:
        delay = min(self.max_delay, self.base_delay * (2 ** (attempt - 1)))
        return delay + random.uniform(0, min(0.5, delay / 4))

    def _is_retryable(self, error: Exception) -> bool:
        name = error.__class__.__name__.lower()
        text = str(error).lower()
        retryable_names = (
            "rate",
            "timeout",
            "connection",
            "overloaded",
            "internalserver",
            "serviceunavailable",
            "apierror",
        )
        retryable_text = (
            "rate limit",
            "timeout",
            "timed out",
            "connection",
            "overloaded",
            "temporarily",
            "try again",
            "internal server",
            "service unavailable",
            "502",
            "503",
            "504",
            "529",
        )
        return any(item in name for item in retryable_names) or any(item in text for item in retryable_text)

    def _is_context_error(self, error: Exception) -> bool:
        text = str(error).lower()
        return any(
            item in text
            for item in (
                "context",
                "too long",
                "maximum context",
                "prompt is too long",
                "token limit",
                "input length",
            )
        )
