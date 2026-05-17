"""
agent.py
LangChain Supervisor Agent using Groq (LLaMA 3 — free tier).

Responsibilities:
  1. Generate citizen-friendly acknowledgement message
  2. Summarise complaint for officer dashboard
  3. Detect if complaint contains multiple issues (decompose)
  4. Suggest auto-routing department if classifier is uncertain
"""
import logging
import json
from typing import Optional
from app.config import get_settings

settings = get_settings()
logger = logging.getLogger(__name__)

# Lazy-load LangChain to avoid import errors if keys not set
_llm = None

def _get_llm():
    global _llm
    if _llm is None:
        try:
            from langchain_groq import ChatGroq
            _llm = ChatGroq(
                api_key=settings.GROQ_API_KEY,
                model=settings.GROQ_MODEL,
                temperature=0.2,
                max_tokens=1024,
            )
        except Exception as e:
            logger.warning(f"Groq LLM init failed: {e}")
            _llm = None
    return _llm


def run_triage_agent(
    complaint_number: str,
    citizen_name: str,
    title: str,
    description: str,
    category: str,
    severity: str,
    location: str,
    sla_label: str,
) -> dict:
    """
    Returns:
        {
          "summary": str,            # 2-line officer summary
          "acknowledgement": str,    # SMS/email text for citizen
          "sub_issues": list[dict],  # [] or [{"category":..., "description":...}]
          "routing_note": str,       # agent's routing reasoning
        }
    """
    llm = _get_llm()
    if llm is None:
        return _fallback_response(complaint_number, citizen_name, title, category, sla_label)

    prompt = f"""
You are JanSetu, an AI assistant for Surat Municipal Corporation's grievance system.
Analyse the following citizen complaint and return a JSON object ONLY — no explanation.

Complaint ID: {complaint_number}
Citizen: {citizen_name}
Title: {title}
Description: {description}
Category detected: {category}
Severity detected: {severity}
Location: {location}
SLA: {sla_label}

Return this exact JSON structure:
{{
  "summary": "<2 sentence summary for the department officer>",
  "acknowledgement": "<friendly SMS message for the citizen, under 160 chars, include complaint ID and SLA>",
  "sub_issues": [
    {{"category": "<category_key>", "description": "<brief description>"}}
  ],
  "routing_note": "<one sentence on which department should handle this and why>"
}}

Rules:
- sub_issues should be [] if there is only ONE issue in the complaint
- sub_issues should list each distinct issue if the complaint mentions MORE than one
- acknowledgement must be under 160 characters
- summary must be 2 sentences max
- category keys must be one of: roads, water, sanitation, electricity, safety, drainage, parks, building, health, transport
- Return ONLY the JSON object, nothing else
"""

    try:
        from langchain_core.messages import HumanMessage
        response = llm.invoke([HumanMessage(content=prompt)])
        content = response.content.strip()
        # Strip any markdown fences
        if content.startswith("```"):
            content = content.split("```")[1]
            if content.startswith("json"):
                content = content[4:]
        result = json.loads(content.strip())
        # Ensure sub_issues is a list
        if not isinstance(result.get("sub_issues"), list):
            result["sub_issues"] = []
        return result
    except Exception as e:
        logger.warning(f"LangChain agent failed: {e} — using fallback")
        return _fallback_response(complaint_number, citizen_name, title, category, sla_label)


def _fallback_response(complaint_number, citizen_name, title, category, sla_label) -> dict:
    return {
        "summary": f"Complaint regarding {title} in the {category} category. Requires field inspection and resolution within the assigned SLA.",
        "acknowledgement": f"Dear {citizen_name}, your complaint {complaint_number} has been registered. Expected resolution: {sla_label}. Helpline: 155303",
        "sub_issues": [],
        "routing_note": f"Route to department handling {category} complaints.",
    }