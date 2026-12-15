from __future__ import annotations

import base64
from collections.abc import AsyncIterator

from openai import APIConnectionError, APIStatusError, APITimeoutError, AsyncOpenAI, RateLimitError

from criba_intake.core.config import Settings
from criba_intake.domain.models import CandidateProfile
from criba_intake.providers.errors import ProviderBadResponse, ProviderQuotaExceeded, ProviderTimeout, ProviderUnavailable
from criba_intake.providers.ledger import CostLedger, CostLimitExceeded, usage_from_response


class OpenAIModelProvider:
    provider_name = "openai"

    def __init__(self, settings: Settings) -> None:
        self.model_id = settings.model_id
        self._timeout = settings.model_timeout_seconds
        self._client = AsyncOpenAI(
            api_key=settings.openai_api_key(),
            timeout=settings.model_timeout_seconds,
            max_retries=2,
        )
        self._ledger = CostLedger(settings.ledger_path, settings.cost_limit_usd)

    async def extract_profile(self, pdf: bytes) -> CandidateProfile:
        try:
            call_id = self._ledger.reserve("extract")
        except CostLimitExceeded:
            raise ProviderUnavailable("tope de costo alcanzado") from None
        file_data = "data:application/pdf;base64," + base64.b64encode(pdf).decode("ascii")
        try:
            response = await self._client.responses.parse(
                model=self.model_id,
                reasoning={"effort": "none"},
                max_output_tokens=1000,
                instructions=(
                    "Extrae únicamente el perfil del CV sintético. No inventes campos. "
                    "Conserva skills como una lista breve."
                ),
                input=[
                    {
                        "role": "user",
                        "content": [
                            {"type": "input_text", "text": "Extrae el perfil de este CV SINTÉTICO."},
                            {
                                "type": "input_file",
                                "filename": "cv-sintetico.pdf",
                                "file_data": file_data,
                                "detail": "low",
                            },
                        ],
                    }
                ],
                text_format=CandidateProfile,
                timeout=self._timeout,
            )
            if response.output_parsed is None:
                raise ProviderBadResponse("respuesta sin perfil estructurado")
            self._ledger.complete(call_id, usage_from_response(response.usage), response.model)
            self.model_id = response.model
            return response.output_parsed
        except Exception as exc:
            self._ledger.fail(call_id, type(exc).__name__)
            raise _map_error(exc) from None

    async def stream_summary(self, profile: CandidateProfile) -> AsyncIterator[str]:
        try:
            call_id = self._ledger.reserve("stream")
        except CostLimitExceeded:
            raise ProviderUnavailable("tope de costo alcanzado") from None
        completed = False
        try:
            async with self._client.responses.stream(
                model=self.model_id,
                reasoning={"effort": "none"},
                max_output_tokens=1000,
                instructions="Resume el perfil sintético en tres oraciones breves en español.",
                input=profile.model_dump_json(),
                timeout=self._timeout,
            ) as stream:
                async for event in stream:
                    if event.type == "response.output_text.delta":
                        yield event.delta
                    elif event.type == "response.completed":
                        completed = True
                if not completed:
                    raise ProviderBadResponse("stream incompleto")
                response = await stream.get_final_response()
                self._ledger.complete(call_id, usage_from_response(response.usage), response.model)
                self.model_id = response.model
        except Exception as exc:
            self._ledger.fail(call_id, type(exc).__name__)
            raise _map_error(exc) from None

    async def aclose(self) -> None:
        await self._client.close()


def _map_error(exc: Exception) -> Exception:
    if isinstance(exc, (ProviderBadResponse, ProviderTimeout, ProviderUnavailable)):
        return exc
    if isinstance(exc, APITimeoutError):
        return ProviderTimeout("el proveedor excedió el timeout")
    if isinstance(exc, RateLimitError):
        body = getattr(exc, "body", None)
        code = body.get("code") if isinstance(body, dict) else None
        if code == "insufficient_quota":
            return ProviderQuotaExceeded("cuota insuficiente")
        return ProviderUnavailable("el proveedor no está disponible")
    if isinstance(exc, APIConnectionError):
        return ProviderUnavailable("el proveedor no está disponible")
    if isinstance(exc, APIStatusError):
        return ProviderBadResponse("el proveedor devolvió un error")
    if isinstance(exc, CostLimitExceeded):
        return ProviderUnavailable("tope de costo alcanzado")
    return ProviderBadResponse("fallo no clasificable del proveedor")
