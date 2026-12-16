"""PageReader over the LLM client seam (PLAN section 3.1, "Reader seam").

The reader sends only the outbound copy of the page; extract() keeps the original, so every
span still verifies against the unredacted source. Redaction happens in the client stack
(RedactingClient), never here.
"""

from __future__ import annotations

from remitwatch.extractor.readers import SYSTEM_PROMPT, ReaderError
from remitwatch.extractor.reply import reply_schema
from remitwatch.llm.types import LLMClient, LLMError, LLMRequest, Message, TextBlock


class LLMPageReader:
    def __init__(self, client: LLMClient, case_id: str, model: str = "claude-opus-5-5",
                 effort: str = "low") -> None:
        self._client = client
        self.case_id = case_id
        self.model = model
        self.effort = effort

    def read(self, labeled_page: str) -> tuple[str, str]:
        request = LLMRequest(
            purpose="extract",
            case_id=self.case_id,
            model=self.model,
            system=SYSTEM_PROMPT,
            messages=[Message(role="user", content=[TextBlock(text=f"<remittance>\n{labeled_page}</remittance>")])],
            output_schema=reply_schema(),
            max_tokens=16000,
            effort=self.effort,
        )
        try:
            response = self._client.complete(request)
        except LLMError as exc:
            raise ReaderError(f"model call failed: {exc}") from exc
        if response.stop_reason in ("refusal", "max_tokens"):
            raise ReaderError(f"model stopped with {response.stop_reason}")
        text = next((b.text for b in response.content if isinstance(b, TextBlock)), None)
        if text is None:
            raise ReaderError("model reply had no text")
        return text, response.model
