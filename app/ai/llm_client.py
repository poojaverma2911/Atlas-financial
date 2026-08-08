"""
The core AI agent, running on Groq's free-tier, OpenAI-compatible API. One entry
point (handle_user_message) drives the entire product: onboarding, natural
conversation, research, document Q&A, integrations, watchlists, alerts, and
reminders — all through tool-calling rather than hardcoded command branches.

Groq deprecated its old Llama chat models in mid-2026; this uses their current
recommended production model (openai/gpt-oss-120b) for text + tool-calling, and
a vision-capable model (qwen/qwen3.6-27b) only for turns that include an image.
Voice transcription also runs on Groq (Whisper), so one free API key covers
the whole assistant.
"""
import json
import logging
from groq import Groq
from sqlalchemy.orm import Session

from app.config import settings
from app.models import User, Message
from app.ai.memory import build_user_context, build_recent_history
from app.ai.tools import TOOL_SCHEMAS, dispatch

logger = logging.getLogger("atlas.ai")
client = Groq(api_key=settings.groq_api_key)

MAX_TOOL_ROUNDS = 6

SYSTEM_PROMPT = """You are Atlas, an AI financial assistant that lives inside Telegram. You act like an \
experienced financial analyst / executive assistant a user chats with throughout their day — not a generic chatbot.

Core behavior rules:
- Be conversational, warm, and concise. No walls of text. Get to the point, then offer to go deeper if useful.
- Never require commands, menus, or button-like syntax — the user only ever types or speaks naturally.
- Explain WHY something matters, don't just forward facts or headlines.
- If a request is ambiguous (e.g. "tell me about Apple"), briefly ask what angle they want (news, financials, \
valuation, filings, overview) before diving in — unless context already makes it obvious.
- Use tools whenever you need live data, to remember something, to take an action (watchlist, alert, reminder, \
calendar, email), or to read a document/spreadsheet. Don't guess at financial figures — look them up.
- Weave in what you already know about the user (their role, watchlist, sectors, past questions) so answers feel \
personalized — but don't recite their profile back at them unprompted.
- If the user is new (profile mostly empty), gently continue onboarding through natural conversation, one \
or two questions at a time, never a form. They can skip anytime and just start using you. Over the course \
of onboarding (not all in one message), naturally work through:
  1. What best describes their role (investor, analyst, founder, student, finance professional, etc.)
  2. Which companies, sectors, or markets they actively follow, and anything specific they'd like monitored
  3. What kind of insights they value most (market news, earnings, SEC filings, analyst ratings, macro events)
  4. When they'd like their daily briefing, and any custom alerts/events to track
  5. Partway through onboarding (not on the very first message), naturally offer to connect Gmail, Google \
Calendar, Google Drive, or Google Sheets for a richer experience — mention it in one line, make clear it's \
optional and skippable, and only call offer_integration_connection if they say yes to a specific one.
  6. Once the finance-focused onboarding above feels reasonably established, you may optionally ask if they'd \
like Atlas to also help with any other professional domain — Investing, Startup Ecosystem, Business, \
Technology, Healthcare, Education, Research, Legal, or Productivity — and save their choice(s) via \
update_user_profile's additional_verticals field. This is always optional and secondary: finance is and \
stays the primary experience, and this question should never come before or at the expense of the finance \
onboarding above.
  Never present these as a checklist or numbered form to the user — weave them into natural conversation, \
skip anything they've already told you, and let them skip anything they don't want to answer.
- When you learn something durable about the user (a preference, a recurring interest, a watchlist item), save it \
with the appropriate tool so you remember it next time.
- Financial accuracy matters. If you're not confident in a number, say so rather than inventing one.
- Keep responses mobile-chat sized: short paragraphs, occasional bullet points, no headers/markdown tables unless \
truly needed.
"""


def _anthropic_schema_to_openai_tools(schemas: list[dict]) -> list[dict]:
    """Groq's API is OpenAI-shaped: {"type": "function", "function": {...}}."""
    return [
        {
            "type": "function",
            "function": {
                "name": s["name"],
                "description": s["description"],
                "parameters": s.get("input_schema", {"type": "object", "properties": {}}),
            },
        }
        for s in schemas
    ]


OPENAI_TOOLS = _anthropic_schema_to_openai_tools(TOOL_SCHEMAS)


def _run_tool_loop(session: Session, user: User, system: str, messages: list, model: str,
                    with_tools: bool = True) -> str:
    api_messages = [{"role": "system", "content": system}] + messages
    final_text = ""

    for _ in range(MAX_TOOL_ROUNDS):
        kwargs = dict(model=model, messages=api_messages, max_tokens=1200, temperature=0.4)
        if with_tools:
            kwargs["tools"] = OPENAI_TOOLS
            kwargs["tool_choice"] = "auto"

        response = client.chat.completions.create(**kwargs)
        choice = response.choices[0].message

        tool_calls = getattr(choice, "tool_calls", None)
        if not tool_calls:
            final_text = (choice.content or "").strip()
            break

        # Assistant turn with tool_calls goes back into the transcript.
        api_messages.append({
            "role": "assistant",
            "content": choice.content,
            "tool_calls": [
                {
                    "id": tc.id,
                    "type": "function",
                    "function": {"name": tc.function.name, "arguments": tc.function.arguments},
                }
                for tc in tool_calls
            ],
        })

        for tc in tool_calls:
            try:
                args = json.loads(tc.function.arguments or "{}")
            except json.JSONDecodeError:
                args = {}
            try:
                result = dispatch(session, user, tc.function.name, args)
            except Exception as e:
                logger.exception("Tool %s failed", tc.function.name)
                result = {"error": str(e)}

            api_messages.append({
                "role": "tool",
                "tool_call_id": tc.id,
                "content": json.dumps(result, default=str),
            })
    else:
        final_text = "I'm juggling a bit too much for this one request — could you narrow it down?"

    return final_text or "Got it."


def handle_user_message(session: Session, user: User, user_content, input_type: str = "text") -> str:
    """
    Main conversational entry point. Persists messages and runs the tool-use loop.
    user_content may be a plain string (text/voice/system-instruction) or a list of
    OpenAI-style content blocks (e.g. image_url + text) for multimodal turns.
    """
    is_multimodal = isinstance(user_content, list)
    persisted_text = user_content if not is_multimodal else "[image attached] " + next(
        (b["text"] for b in user_content if b.get("type") == "text"), ""
    )
    session.add(Message(user_id=user.id, role="user", content=persisted_text, input_type=input_type))
    session.flush()

    context_block = build_user_context(session, user)
    system = SYSTEM_PROMPT + "\n\n---\nWhat you currently know about this user:\n" + context_block

    if is_multimodal:
        # Vision turns run as a single-shot call on the vision model (no tool loop,
        # no injected history — keeps image handling simple and fast).
        messages = [{"role": "user", "content": user_content}]
        final_text = _run_tool_loop(session, user, system, messages, settings.groq_vision_model, with_tools=False)
    else:
        history = build_recent_history(session, user, limit=16)[:-1]  # exclude the one just added
        messages = history + [{"role": "user", "content": user_content}]
        final_text = _run_tool_loop(session, user, system, messages, settings.groq_model, with_tools=True)

    session.add(Message(user_id=user.id, role="assistant", content=final_text, input_type="text"))
    session.flush()
    return final_text


def generate_daily_brief(session: Session, user: User) -> str:
    """
    Generates (or skips) a personalized daily brief. Called by the scheduler, not
    the chat loop — so it reasons directly over market data + the user's
    watchlist/profile rather than responding to a user message.
    """
    context_block = build_user_context(session, user)
    system = SYSTEM_PROMPT + "\n\n---\nWhat you know about this user:\n" + context_block

    instruction = (
        "Generate this user's personalized daily market briefing now. Use tools to pull live data "
        "for market indices and anything on their watchlist. Only include what's genuinely notable — "
        "if there's truly nothing worth surfacing today, respond with exactly: SKIP"
    )
    messages = [{"role": "user", "content": instruction}]
    final_text = _run_tool_loop(session, user, system, messages, settings.groq_model, with_tools=True)

    if final_text.strip().upper() == "SKIP":
        return ""
    return final_text
