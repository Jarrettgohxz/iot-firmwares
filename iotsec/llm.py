"""The LLM layer: streaming completions over LiteLLM, imported lazily and never at import time (NOTES-SIMPLE.txt section 6)."""

from __future__ import annotations


class LLMError(Exception):
    pass


class LLM:
    def __init__(self, config):
        self.config = config
        self._litellm = None

    def _provider(self):
        if self._litellm is None:
            try:
                import litellm
            except ImportError:
                raise LLMError(
                    "LLM unavailable: litellm is not installed "
                    "(pip install litellm)")
            self._litellm = litellm
        return self._litellm

    def check(self):
        missing = self.config.llm_missing()
        if missing:
            raise LLMError(
                "LLM unavailable: %s %s not set (set %s)"
                % (", ".join(missing),
                   "is" if len(missing) == 1 else "are",
                   " and ".join(self.config.llm_remedy())))
        self._provider()

    def stream(self, messages, system=None):
        self.check()
        return self._iterate(messages, system)

    def complete(self, messages, system=None):
        return "".join(self.stream(messages, system))

    def _kwargs(self, messages, system):
        config = self.config
        payload = list(messages)
        if system is None:
            system = config.system_prompt
        if system:
            payload = [{"role": "system", "content": system}] + payload

        kwargs = {"model": config.model, "messages": payload, "stream": True}
        if config.api_base:
            kwargs["api_base"] = config.api_base
        if config.api_key:
            kwargs["api_key"] = config.api_key
        if config.temperature is not None:
            kwargs["temperature"] = config.temperature
        return kwargs

    def _iterate(self, messages, system):
        provider = self._provider()
        try:
            for part in provider.completion(**self._kwargs(messages, system)):
                choices = getattr(part, "choices", None)
                if not choices:
                    continue
                delta = getattr(choices[0], "delta", None)
                chunk = getattr(delta, "content", None) if delta else None
                if chunk:
                    yield chunk
        except Exception as exc:
            raise LLMError("LLM call failed: %s" % exc)
