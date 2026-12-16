import os
import time
from pathlib import Path
from typing import Any, Optional

import yaml

from idos.ai.llm import LLMClient, LLMResponse, redact_sensitive_text
from idos.resilience.adaptive import AdaptiveRouter
from idos.resilience.circuit import CircuitBreaker
from idos.resilience.ratelimit import RateLimiter


class LLMService:
    """Centralized LLM access point with automatic provider selection,
    rate limiting, circuit breaking, and adaptive routing.

    All workers should use this via config.get("llm_service") instead of
    creating LLMClient instances directly.
    """

    def __init__(self, config_path: str | Path | None = None):
        cfg = self._load_config(config_path or self._default_config_path())
        llm_cfg = cfg.get("llm", cfg)
        self._init_from_config(llm_cfg)

    @classmethod
    def from_config(cls, cfg: dict) -> "LLMService":
        svc = cls.__new__(cls)
        llm_cfg = cfg.get("llm", cfg)
        svc._init_from_config(llm_cfg)
        return svc

    @staticmethod
    def _default_config_path() -> Path:
        return Path("idos-config") / "models.yml"

    @staticmethod
    def _load_config(path: str | Path) -> dict:
        path = Path(path)
        if not path.exists():
            print(f"[LLM] Config {path} not found, using defaults")
            return {"llm": {"default_provider": "gemini", "providers": {}}}
        with open(path, encoding="utf-8") as f:
            return yaml.safe_load(f) or {}

    def _init_from_config(self, llm_cfg: dict):
        self.default_provider = llm_cfg.get("default_provider", "gemini")
        providers_cfg = llm_cfg.get("providers", {})

        self.clients: dict[str, LLMClient] = {}
        self.circuit_breakers: dict[str, CircuitBreaker] = {}
        self.rate_limiters: dict[str, RateLimiter] = {}
        self.provider_limits: dict[str, dict] = {}
        self.blocked_providers: dict[str, dict[str, Any]] = {}
        self.provider_errors: dict[str, dict[str, Any]] = {}
        self.capacity_exhausted = False
        self.capacity_failure: dict[str, Any] | None = None

        cb_cfg = llm_cfg.get("circuit_breaker", {})
        cb_threshold = cb_cfg.get("failure_threshold", 3)
        cb_timeout = cb_cfg.get("recovery_timeout", 60)

        for name, pcfg in providers_cfg.items():
            self.clients[name] = LLMClient(
                provider=name,
                model=pcfg["model"],
                fallback_model=pcfg.get("fallback", ""),
                fallback_providers=[],
                openai_reasoning_effort=pcfg.get("reasoning_effort", "low"),
                openai_max_completion_tokens=pcfg.get("max_completion_tokens"),
            )
            self.circuit_breakers[name] = CircuitBreaker(
                name=name,
                failure_threshold=cb_threshold,
                recovery_timeout=cb_timeout,
            )
            self.rate_limiters[f"{name}:rpm"] = RateLimiter(
                max_calls=pcfg.get("rpm", 30), window_seconds=60
            )
            self.rate_limiters[f"{name}:rpd"] = RateLimiter(
                max_calls=pcfg.get("rpd", 1000), window_seconds=86400
            )
            self.provider_limits[name] = {
                "rpm": pcfg.get("rpm", 30),
                "rpd": pcfg.get("rpd", 1000),
                "task_types": pcfg.get("task_types", []),
                "disabled_task_types": pcfg.get("disabled_task_types", []),
                "fallback_only": pcfg.get("fallback_only", False),
            }

        self.fallback_order = llm_cfg.get("fallback_order", [])
        self.router = AdaptiveRouter()

        for name, pcfg in providers_cfg.items():
            if not pcfg.get("fallback_only", False):
                self.router.register(name, pcfg.get("task_types", []))

    def _rank_providers(self, task_type: str = "analysis",
                        provider_hint: str | None = None) -> list[str]:
        def supports_task(provider: str) -> bool:
            limits = self.provider_limits.get(provider, {})
            return task_type not in limits.get("disabled_task_types", [])

        ordered = []
        if provider_hint and provider_hint in self.clients and supports_task(provider_hint):
            ordered.append(provider_hint)
        best = self.router.select(task_type)
        if best and best not in ordered and supports_task(best):
            ordered.append(best)
        for entry in self.fallback_order:
            p = entry.get("provider")
            if p in self.clients and p not in ordered and supports_task(p):
                ordered.append(p)
        for p in self.clients:
            if p not in ordered and supports_task(p):
                ordered.append(p)
        # Paid last-resort providers must stay after the existing providers,
        # even when adaptive outcomes would otherwise promote them.
        return sorted(ordered, key=lambda p: self.provider_limits.get(p, {}).get("fallback_only", False))

    def _block_provider_for_local_limit(self, provider: str, limit_name: str, limiter: RateLimiter) -> dict[str, Any]:
        delay = limiter.retry_after_seconds(provider)
        block = {
            "status_code": 429,
            "source": "local_rate_limit",
            "limit": limit_name,
            "retry_after_seconds": delay,
            "rate_limit_reset_seconds": delay,
        }
        if not hasattr(self, "blocked_providers"):
            self.blocked_providers = {}
        self.blocked_providers[provider] = block
        return {"provider": provider, **block}

    def generate(
        self,
        prompt: str,
        system_prompt: str = "",
        temperature: float = 0.3,
        max_tokens: int = 4096,
        task_type: str = "analysis",
        provider_hint: str | None = None,
        response_format: str | None = None,
    ) -> LLMResponse:
        providers = self._rank_providers(task_type, provider_hint)
        first_error = ""
        capacity_failures: list[dict[str, Any]] = []
        start = time.time()

        print(f"\n{'='*60}")
        print(f"[LLM] Task: {task_type} | Providers: {', '.join(providers)}")
        print(f"[LLM] SYSTEM: {(system_prompt[:200] + '...') if len(system_prompt) > 200 else system_prompt}")
        print(f"[LLM] PROMPT: {(prompt[:200] + '...') if len(prompt) > 200 else prompt}")

        for provider in providers:
            if provider in getattr(self, "blocked_providers", {}):
                print(f"[LLM] {provider}: cuota agotada en esta corrida, skipping")
                continue
            cb = self.circuit_breakers.get(provider)
            if cb and not cb.is_available:
                print(f"[LLM] {provider}: circuit OPEN, skipping")
                continue

            rl_rpm = self.rate_limiters.get(f"{provider}:rpm")
            rl_rpd = self.rate_limiters.get(f"{provider}:rpd")
            if rl_rpm and not rl_rpm.allow(provider):
                remaining = rl_rpm.remaining(provider)
                print(f"[LLM] {provider}: RPM limit reached ({remaining} remaining this min), deferring")
                capacity_failures.append(self._block_provider_for_local_limit(provider, "rpm", rl_rpm))
                continue
            if rl_rpd and not rl_rpd.allow(provider):
                remaining = rl_rpd.remaining(provider)
                print(f"[LLM] {provider}: RPD limit reached ({remaining} remaining today), deferring")
                capacity_failures.append(self._block_provider_for_local_limit(provider, "rpd", rl_rpd))
                continue

            client = self.clients[provider]
            if rl_rpm:
                rl_rpm.record(provider)
            if rl_rpd:
                rl_rpd.record(provider)

            print(f"\n{'─'*50}")
            print(f"[LLM] Trying {provider}/{client.model}...")

            if response_format:
                resp = client.generate(
                    prompt, system_prompt, temperature, max_tokens,
                    response_format=response_format,
                )
            else:
                resp = client.generate(prompt, system_prompt, temperature, max_tokens)

            if resp.success:
                self.router.record_outcome(provider, True, resp.latency_ms)
                if cb:
                    cb.record_success()
                remaining_rpm = rl_rpm.remaining(provider) if rl_rpm else "?"
                remaining_rpd = rl_rpd.remaining(provider) if rl_rpd else "?"
                print(f"[LLM] {provider}: OK ({resp.latency_ms}ms, {resp.tokens_in}→{resp.tokens_out} tok, "
                      f"RPM left={remaining_rpm}, RPD left={remaining_rpd})")
                print(f"{'='*60}\n")
                return resp
            else:
                self.router.record_outcome(provider, False, resp.latency_ms)
                if cb:
                    cb.record_failure()
                if resp.status_code in (402, 429):
                    block = {
                        "status_code": resp.status_code,
                        "retry_after_seconds": resp.retry_after_seconds,
                        "rate_limit_remaining_tokens": resp.rate_limit_remaining_tokens,
                        "rate_limit_reset_seconds": resp.rate_limit_reset_seconds,
                    }
                    self.blocked_providers.setdefault(provider, block)
                    capacity_failures.append({"provider": provider, **block})
                safe_error = redact_sensitive_text(resp.error)
                if not hasattr(self, "provider_errors"):
                    self.provider_errors = {}
                self.provider_errors[provider] = {"status_code": resp.status_code, "error": safe_error[:500]}
                if not first_error:
                    first_error = safe_error
                print(f"[LLM] {provider}: FAILED - {safe_error[:150]}")
                if resp.status_code not in (402, 429):
                    time.sleep(2)
                continue

        all_blocked = bool(providers) and all(
            provider in getattr(self, "blocked_providers", {}) for provider in providers
        )
        self.capacity_exhausted = all_blocked
        if all_blocked and capacity_failures:
            self.capacity_failure = capacity_failures[-1]
        elif all_blocked and not getattr(self, "capacity_failure", None):
            self.capacity_failure = next(({'provider': provider, **self.blocked_providers[provider]} for provider in reversed(providers) if provider in getattr(self, "blocked_providers", {})), None)
        elif not all_blocked:
            self.capacity_failure = None
        print(f"{'='*60}\n")
        failure = getattr(self, "capacity_failure", None) or {}
        return LLMResponse(
            content="", success=False,
            error=redact_sensitive_text(first_error or "All providers failed"),
            latency_ms=int((time.time() - start) * 1000),
            provider=str(failure.get("provider", "")),
            status_code=failure.get("status_code"),
            retry_after_seconds=failure.get("retry_after_seconds"),
            rate_limit_remaining_tokens=failure.get("rate_limit_remaining_tokens"),
            rate_limit_reset_seconds=failure.get("rate_limit_reset_seconds"),
        )

    def generate_structured(
        self,
        prompt: str,
        system_prompt: str = "",
        temperature: float = 0.1,
        max_tokens: int = 4096,
        task_type: str = "analysis",
        provider_hint: str | None = None,
    ) -> dict[str, Any]:
        from idos.resilience.self_healing import SelfHealer
        import json
        import re

        structured_prompt = (
            f"{prompt}\n\nIMPORTANTE: Responde ÚNICAMENTE con JSON válido. "
            "No incluyas markdown, ni ```json, ni explicaciones adicionales. "
            "Solo el objeto JSON."
        )
        resp = self.generate(
            structured_prompt, system_prompt, temperature, max_tokens,
            task_type=task_type, provider_hint=provider_hint,
            response_format="json",
        )
        if not resp.success:
            return {"error": resp.error, "_raw": resp.content}

        cleaned = resp.content.strip()
        cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned)
        cleaned = re.sub(r"\s*```$", "", cleaned)
        cleaned = cleaned.strip()
        cleaned = re.sub(r"(?<!\\)\\(?![/\"\\bftnru])", "\\\\", cleaned)
        cleaned = re.sub(r",\s*([\]}])", r"\1", cleaned)

        parse_error: json.JSONDecodeError | None = None
        try:
            return json.loads(cleaned)
        except json.JSONDecodeError as exc:
            parse_error = exc

        collapsed = re.sub(r"\s+", " ", cleaned)
        try:
            return json.loads(collapsed)
        except json.JSONDecodeError as exc:
            parse_error = exc

        healer = SelfHealer()
        result = healer.parse_with_healing(cleaned)
        if result is not None:
            return result

        match = re.search(r"\{.*\}", cleaned, re.DOTALL)
        if match:
            try:
                return json.loads(match.group())
            except json.JSONDecodeError as exc:
                parse_error = exc

        detail = (
            f" at line {parse_error.lineno}, column {parse_error.colno}: {parse_error.msg}"
            if parse_error else " (JSON recovery failed)"
        )
        print(f"[LLM] Failed to parse JSON{detail}; response length={len(resp.content)}")
        return {"error": f"Failed to parse JSON{detail}", "_raw": resp.content}

    def health(self) -> dict[str, Any]:
        status = {}
        for name in self.clients:
            cb = self.circuit_breakers.get(name)
            limits = self.provider_limits.get(name, {})
            rl_rpm = self.rate_limiters.get(f"{name}:rpm")
            rl_rpd = self.rate_limiters.get(f"{name}:rpd")
            status[name] = {
                "model": self.clients[name].model,
                "circuit": cb.state if cb else "unknown",
                "rpm_remaining": rl_rpm.remaining(name) if rl_rpm else "?",
                "rpd_remaining": rl_rpd.remaining(name) if rl_rpd else "?",
                "limits": limits,
                "last_failure": getattr(self, "provider_errors", {}).get(name),
            }
        return status

    def model(self) -> str:
        client = getattr(self, "clients", {}).get(self.default_provider)
        return client.model if client is not None else ""
