from dataclasses import dataclass, field
import time
from typing import Any

from app.agent.schemas import TurnMetricsSummary


@dataclass
class TurnMetricsCollector:
    """Collects per-turn execution metrics for Phase 10 evaluation."""

    provider: str = ""
    model: str = ""
    llm_requests: int = 0
    mcp_tool_calls: int = 0
    tool_names: list[str] = field(default_factory=list)
    tool_durations_ms: list[dict[str, Any]] = field(default_factory=list)
    input_tokens: int | None = None
    output_tokens: int | None = None
    error_categories: list[str] = field(default_factory=list)
    state_transitions: list[str] = field(default_factory=list)
    safety_rejection_count: int = 0
    _start_time: float = field(default_factory=time.perf_counter)

    def record_llm_call(
        self,
        *,
        provider: str,
        model: str,
        input_tokens: int | None,
        output_tokens: int | None,
    ) -> None:
        self.llm_requests += 1
        self.provider = provider
        self.model = model
        if input_tokens is not None:
            self.input_tokens = (self.input_tokens or 0) + input_tokens
        if output_tokens is not None:
            self.output_tokens = (self.output_tokens or 0) + output_tokens

    def record_tool_call(
        self,
        *,
        tool_name: str,
        duration_ms: int,
        error_code: str | None = None,
    ) -> None:
        self.mcp_tool_calls += 1
        self.tool_names.append(tool_name)
        self.tool_durations_ms.append(
            {"tool": tool_name, "duration_ms": duration_ms}
        )
        if error_code:
            self.error_categories.append(error_code)

    def record_safety_rejection(self, code: str) -> None:
        self.safety_rejection_count += 1
        self.error_categories.append(code)

    def record_transition(self, from_state: str, to_state: str) -> None:
        if from_state != to_state:
            self.state_transitions.append(f"{from_state}->{to_state}")

    def finalize(self) -> TurnMetricsSummary:
        latency_ms = int((time.perf_counter() - self._start_time) * 1000)
        return TurnMetricsSummary(
            llm_requests=self.llm_requests,
            mcp_tool_calls=self.mcp_tool_calls,
            tool_names=self.tool_names,
            tool_durations_ms=self.tool_durations_ms,
            overall_latency_ms=latency_ms,
            input_tokens=self.input_tokens,
            output_tokens=self.output_tokens,
            provider=self.provider,
            model=self.model,
            error_categories=self.error_categories,
            state_transitions=self.state_transitions,
            safety_rejection_count=self.safety_rejection_count,
        )
