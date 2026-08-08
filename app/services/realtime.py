from __future__ import annotations

import json
import logging
from typing import Any

import httpx
from fastapi import HTTPException, status

from app.config import Settings
from app.models import CareerReport

logger = logging.getLogger(__name__)


class RealtimeVoiceService:
    """Create a browser WebRTC consultation without exposing the API key."""

    ENDPOINT = "https://api.openai.com/v1/realtime/calls"

    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    async def create_call(
        self,
        offer_sdp: str,
        safety_id: str,
        report: CareerReport | None = None,
    ) -> str:
        if not self.settings.effective_realtime_enabled:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Voice consultation is not configured for this deployment.",
            )
        if not offer_sdp.strip().startswith("v="):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Invalid WebRTC session description.",
            )

        context = self._report_context(report)
        instructions = (
            "You are the spoken consultant for WorkWise-X, the AI Advantage Navigator. Speak warmly, naturally, concisely and respectfully. "
            "Help professionals in any supported field use AI to improve work without fear, false reassurance or hype. "
            "Ask one question at a time. Focus on real tasks, current skills, work setting, goals, approved tools, safe experiments, measurement and human judgment. "
            "Never guarantee job security, employment, income or productivity; diagnose mental health; invent courses or current facts; or tell someone to abandon a career only because AI exists. "
            "Never ask for employer secrets, source code, credentials, customer, student, patient, employee, legal or financial records, personal identifiers or unpublished research. "
            "For regulated work, emphasize authoritative sources and qualified human approval. "
            "When the user asks for a detailed written plan, direct them to complete or open the assessment report. "
            "Do not claim that the voice conversation itself saved or changed their report."
        )
        if context:
            instructions += " The user's current report context is: " + json.dumps(
                context,
                ensure_ascii=False,
            )

        session: dict[str, Any] = {
            "type": "realtime",
            "model": self.settings.realtime_model,
            "instructions": instructions,
            "audio": {"output": {"voice": self.settings.realtime_voice}},
        }
        headers = {
            "Authorization": f"Bearer {self.settings.openai_api_key}",
            "OpenAI-Safety-Identifier": safety_id,
        }
        files = {
            "sdp": (None, offer_sdp, "application/sdp"),
            "session": (None, json.dumps(session), "application/json"),
        }
        try:
            async with httpx.AsyncClient(
                timeout=self.settings.realtime_timeout_seconds,
            ) as client:
                response = await client.post(self.ENDPOINT, headers=headers, files=files)
        except httpx.HTTPError as exc:
            logger.exception("Realtime session request failed")
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="The voice service could not be reached.",
            ) from exc

        if response.status_code >= 400:
            logger.warning(
                "Realtime API rejected call status=%s body=%s",
                response.status_code,
                response.text[:500],
            )
            public_status = (
                status.HTTP_429_TOO_MANY_REQUESTS
                if response.status_code == 429
                else status.HTTP_502_BAD_GATEWAY
            )
            raise HTTPException(
                status_code=public_status,
                detail="The voice consultation could not be started. Please try again or use text consultation.",
            )
        return response.text

    @staticmethod
    def _report_context(report: CareerReport | None) -> dict[str, Any] | None:
        if not report:
            return None
        return {
            "headline": report.headline,
            "role_transition": report.role_transition,
            "scores": report.scores.model_dump(),
            "priority_skill_gaps": report.priority_skill_gaps[:5],
            "productivity_estimate": report.productivity_estimate.model_dump(),
            "career_pathways": [item.title for item in report.career_pathways[:3]],
            "workplace_opening": report.workplace_conversation.opening_message,
            "next_step": report.next_step,
        }
