"""
Gatekeeper Agent for DukanAgent.
Main router agent — detects dialect, extracts intent/entities,
routes to the Operations Agent, and composes dialect-appropriate replies.
Implements:
  - Antigravity: mid-conversation dialect switching
  - Long-term Memory: persists dialect, city, products across sessions via SQLite
  - Vision: multimodal product identification from uploaded images
  - TTS: optional text-to-speech output for all responses
"""

import os
import json
from pathlib import Path
from typing import Any

import google.genai as genai
from google.genai import types as genai_types

from dukan_agent.utils.dialect_detector import detect_dialect, detect_dialect_switch
from dukan_agent.utils.response_formatter import (
    format_product_response,
    format_order_total,
    format_not_found,
    format_greeting,
)
from dukan_agent.agents.operations_agent import query_operations
from dukan_agent.security.data_masking import mask_pii, safe_log
from dukan_agent.security.input_sanitization import sanitize_input, get_security_alert_message
from dukan_agent.memory.memory_manager import MemoryManager, UserContext
from dukan_agent.vision.image_analyzer import identify_product_from_image, format_vision_response
from dukan_agent.voice.tts import synthesize_and_play, synthesize
from dukan_agent.cache.response_cache import get_global_cache
from dukan_agent.tools.fuzzy_search import fuzzy_search, format_suggestions


# ── Supported intents (9 total × 3 dialects = 27 response paths) ─────────────
_SUPPORTED_INTENTS = {
    "price_inquiry",
    "purchase_request",
    "shipping_check",
    "order_tracking",
    "availability_check",
    "complaint",
    "return_request",
    "product_recommendation",
    "upsell_inquiry",
    "greeting",
    "unknown",
}

_SYSTEM_INSTRUCTION = """
You are DukanAgent (دكان إيجنت), a helpful retail assistant for an Arabic e-commerce store.

Your job:
1. Detect the customer's Arabic dialect (Saudi, Egyptian, or Emirati).
2. Extract the customer's INTENT from the list below.
3. Extract entities: product_name (Arabic or English), city (Arabic), quantity (integer, default 1).
4. Return a valid JSON object with these fields:
   {
     "dialect": "saudi"|"egyptian"|"emirati",
     "intent": "<one of the intents below>",
     "product_name": "<extracted name or null>",
     "city": "<extracted city or null>",
     "quantity": <integer>
   }

Intents:
  price_inquiry        — asking for a product price
  purchase_request     — wants to buy / place an order
  shipping_check       — asking about shipping cost or delivery time
  order_tracking       — asking about an existing order status
  availability_check   — asking if a product is in stock / available
  complaint            — reporting a problem with a product or delivery
  return_request       — wants to return or exchange a product
  product_recommendation — asking for a recommendation / best product
  upsell_inquiry       — asking for a premium / better version of a product
  greeting             — just saying hello
  unknown              — cannot determine intent

Rules:
- Always respond with valid JSON only. No prose, no markdown.
- If no dialect indicators are found, default to "saudi".
- If no quantity is mentioned, use 1.
- Only extract cities from: الرياض, جدة, الدمام, القاهرة, دبي, أبو ظبي
- Do not invent products or prices. Your role is extraction only.
{memory_block}
"""


def _get_client() -> genai.Client:
    """Initialise the Gemini client with Replit AI Integrations credentials."""
    base_url = os.environ.get("AI_INTEGRATIONS_GEMINI_BASE_URL")
    api_key  = os.environ.get("AI_INTEGRATIONS_GEMINI_API_KEY", "placeholder")
    if base_url:
        return genai.Client(api_key=api_key, http_options={"base_url": base_url})
    return genai.Client(api_key=api_key)


def _extract_intent_and_entities(
    user_input: str,
    memory_block: str = "",
    dialect_hint: str = "saudi",
) -> dict[str, Any]:
    """
    Use Gemini (with two-tier cache) to extract dialect, intent, and entities.

    Cache behaviour:
      - Checks in-memory LRU → SQLite before calling Gemini.
      - Stores the result in both tiers after a cache miss.
      - TTL is intent-aware: static intents (greeting, unknown) cache for 24 h;
        dynamic intents cache for 1 h.

    Args:
        user_input: Raw customer message.
        memory_block: Optional memory context injected into the system prompt.
        dialect_hint: Current dialect (used as cache dimension).

    Returns:
        Parsed dict with dialect, intent, product_name, city, quantity.
    """
    cache = get_global_cache()

    # ── Cache lookup (Tier 1 + 2) ────────────────────────────────────────
    # We only cache when there is no memory_block injected, because memory
    # context is user-specific and would make the cache key explosion large.
    can_cache = not memory_block
    if can_cache:
        cached = cache.get(user_input, dialect_hint)
        if cached is not None:
            return cached

    # ── Gemini call ──────────────────────────────────────────────────────
    client = _get_client()
    system = _SYSTEM_INSTRUCTION.replace(
        "{memory_block}",
        f"\n\nUser memory context:\n{memory_block}" if memory_block else "",
    )

    response = client.models.generate_content(
        model="gemini-2.5-flash",
        contents=[{"role": "user", "parts": [{"text": user_input}]}],
        config=genai_types.GenerateContentConfig(
            system_instruction=system,
            max_output_tokens=512,
            temperature=0.1,
        ),
    )

    raw = (response.text or "{}").strip()
    if raw.startswith("```"):
        raw = raw.split("```")[1]
        if raw.startswith("json"):
            raw = raw[4:]
    raw = raw.strip()

    try:
        result = json.loads(raw)
    except json.JSONDecodeError:
        result = {
            "dialect": "saudi",
            "intent":  "unknown",
            "product_name": None,
            "city":     None,
            "quantity": 1,
        }

    # Normalise intent — fall back to "unknown" if unrecognised
    if result.get("intent") not in _SUPPORTED_INTENTS:
        result["intent"] = "unknown"

    # ── Cache store ──────────────────────────────────────────────────────
    if can_cache:
        cache.set(user_input, dialect_hint, result)

    return result


class GatekeeperAgent:
    """
    Main router agent for DukanAgent.

    Manages conversation state, dialect detection, security checks,
    entity extraction, routing to the Operations Agent, and long-term memory.

    Args:
        user_id: Stable identifier for the customer (used as memory key).
                 Defaults to "demo_user" for CLI demos.
        session_id: Optional session ID. Auto-generated if not provided.
    """

    def __init__(
        self,
        user_id: str = "demo_user",
        session_id: str | None = None,
        tts_enabled: bool = False,
    ) -> None:
        self.memory = MemoryManager(user_id=user_id, session_id=session_id)
        self.current_dialect: str = "saudi"
        self.session_context: dict[str, Any] = {}
        self.tts_enabled: bool = tts_enabled
        self._last_audio_path: str | None = None

        # Load persisted preferences and seed session context from memory
        ctx = self.memory.load_context()
        if ctx.preferred_dialect:
            self.current_dialect = ctx.preferred_dialect
        if ctx.preferred_city:
            self.session_context["last_city"] = ctx.preferred_city
        if ctx.last_product_ar:
            self.session_context["last_product"] = ctx.last_product_ar

    def greet_returning_user(self) -> str | None:
        """
        Generate a memory-aware greeting for a returning user.

        Returns None for first-time users (caller should use format_greeting instead).

        Returns:
            Proactive greeting string or None.
        """
        ctx = self.memory.load_context()
        return ctx.build_proactive_greeting(dialect=self.current_dialect)

    def process_message(self, user_input: str) -> str:
        """
        Process a customer message end-to-end with long-term memory.

        Flow:
        1. Security sanitization
        2. Dialect switch detection (Antigravity feature)
        3. Load memory context
        4. LLM intent + entity extraction (with memory injected into prompt)
        5. Operations Agent data query (falls back to remembered city/product)
        6. Dialect-aware response formatting
        7. Persist turn + updated preferences to SQLite

        Args:
            user_input: Raw message from the customer.

        Returns:
            Formatted Arabic response in the detected/current dialect.
        """
        # --- 1. Security check ---
        sanitization = sanitize_input(user_input)
        if not sanitization.is_safe:
            print(safe_log("BLOCKED", user_input))
            return get_security_alert_message(sanitization, self.current_dialect)

        # --- 2. Antigravity: dialect switch detection ---
        switch = detect_dialect_switch(user_input)
        if switch:
            self.current_dialect = switch
            self.memory.update_dialect_preference(switch)
            ack = {
                "saudi": "حسناً يا غالي، رح أتكلم معك باللهجة السعودية من الحين.",
                "egyptian": "تمام يا باشا، هكلمك بالمصري من دلوقتي.",
                "emirati": "هيه، أتكلم معك بالإماراتي من عقب.",
            }
            response = ack.get(switch, "")
            self.memory.save_user_turn(mask_pii(user_input), dialect=switch, intent="dialect_switch")
            self.memory.save_assistant_turn(response, dialect=switch)
            self._speak(response)
            return response

        # --- 3. Greeting detection (fast path, memory-aware) ---
        greetings = ["السلام", "مرحبا", "هلا", "أهلا", "صباح", "مساء", "ازيك", "كيف"]
        if any(g in user_input for g in greetings) and len(user_input) < 40:
            dialect_result = detect_dialect(user_input)
            self.current_dialect = dialect_result.dialect

            # Check if returning user — offer personalised greeting
            ctx = self.memory.load_context()
            proactive = ctx.build_proactive_greeting(dialect=self.current_dialect)
            response = proactive if proactive else format_greeting(self.current_dialect)

            self.memory.save_user_turn(mask_pii(user_input), dialect=self.current_dialect, intent="greeting")
            self.memory.save_assistant_turn(response, dialect=self.current_dialect)
            self.memory.update_dialect_preference(self.current_dialect)
            self._speak(response)
            return response

        # --- 4. Load memory context for prompt injection ---
        ctx = self.memory.load_context()
        memory_block = ctx.to_system_context_block(self.current_dialect)

        # --- 5. LLM extraction (cache-first) ---
        extracted = _extract_intent_and_entities(
            user_input,
            memory_block=memory_block,
            dialect_hint=self.current_dialect,
        )

        # Update dialect
        llm_dialect = extracted.get("dialect", self.current_dialect)
        dialect_result = detect_dialect(user_input)
        if dialect_result.confidence >= 0.6:
            self.current_dialect = dialect_result.dialect
        elif llm_dialect in ("saudi", "egyptian", "emirati"):
            self.current_dialect = llm_dialect

        intent = extracted.get("intent", "unknown")
        product_name = extracted.get("product_name")
        city = extracted.get("city")
        quantity = int(extracted.get("quantity") or 1)

        # Update in-session context
        if product_name:
            self.session_context["last_product"] = product_name
        if city:
            self.session_context["last_city"] = city

        # Fall back to remembered values from memory when user doesn't repeat them
        effective_product = product_name or self.session_context.get("last_product")
        effective_city = city or self.session_context.get("last_city")

        # --- 6. Operations Agent query ---
        ops_data = query_operations(
            intent=intent,
            product_name=effective_product,
            city=effective_city,
            quantity=quantity,
        )

        # --- 7. Format response ---
        response = self._format_response(intent, ops_data, effective_product)

        # --- 8. Persist to long-term memory ---
        self.memory.save_user_turn(
            mask_pii(user_input),
            dialect=self.current_dialect,
            intent=intent,
        )
        self.memory.save_assistant_turn(response, dialect=self.current_dialect)
        self.memory.update_dialect_preference(self.current_dialect)

        if ops_data.get("product_found") and ops_data.get("product_name_ar"):
            self.memory.record_product(
                product_name_ar=ops_data["product_name_ar"],
                product_name_en=ops_data.get("product_name_en"),
                price_sar=ops_data.get("price"),
                city=effective_city,
                interaction=intent if intent in ("inquiry", "purchase_request") else "inquiry",
                dialect=self.current_dialect,
            )

        self._speak(response)
        return response

    def _format_response(
        self,
        intent: str,
        ops_data: dict[str, Any],
        queried_product: str | None,
    ) -> str:
        """
        Build the final dialect-appropriate response from Operations data.

        Fallback / Agentic Loop:
          When a product is not found by exact match, the agent runs a fuzzy
          search and suggests similar items before giving up.  If nothing is
          found at all, it asks a clarifying question instead of returning a
          blank error.
        """
        from dukan_agent.utils.response_formatter import (
            format_availability_check,
            format_complaint,
            format_return_request,
            format_product_recommendation,
            format_upsell,
            format_clarification_request,
        )

        dialect = self.current_dialect

        # ── Complaint / Return — no product lookup needed ─────────────────
        if intent == "complaint":
            return format_complaint(dialect, product_name=queried_product)

        if intent == "return_request":
            return format_return_request(dialect, product_name=queried_product)

        # ── Product Recommendation ────────────────────────────────────────
        if intent == "product_recommendation":
            recs = ops_data.get("recommendations", [])
            return format_product_recommendation(dialect, recs)

        # ── Product not found → Fallback / Agentic Loop ───────────────────
        if not ops_data["product_found"]:
            if queried_product:
                # Step 1: Fuzzy search for close matches
                candidates = fuzzy_search(queried_product, top_k=3, min_score=0.15)
                suggestions = format_suggestions(candidates, dialect=dialect)
                return format_not_found(dialect, queried_product, suggestions=suggestions)
            else:
                # Step 2: No product name at all → ask clarifying question
                query_placeholder = {
                    "saudi": "طلبك",
                    "egyptian": "طلبك",
                    "emirati": "طلبك",
                }.get(dialect, "طلبك")
                return format_clarification_request(dialect, query_placeholder)

        # ── Standard product data ─────────────────────────────────────────
        product_data = {
            "product_name_ar": ops_data.get("product_name_ar", ""),
            "price_sar":       ops_data.get("price", 0),
            "stock_quantity":  ops_data.get("stock", 0),
        }

        shipping_data = None
        if ops_data.get("city"):
            shipping_data = {
                "found":            True,
                "city":             ops_data["city"],
                "shipping_cost_sar": ops_data.get("shipping_cost", 0),
                "delivery_days":    ops_data.get("delivery_days", 0),
                "is_free":          ops_data.get("free_shipping", False),
            }

        # ── Availability check ────────────────────────────────────────────
        if intent == "availability_check":
            return format_availability_check(dialect, product_data)

        # ── Upsell inquiry ────────────────────────────────────────────────
        if intent == "upsell_inquiry":
            upsells = ops_data.get("upsell_candidates", [])
            return format_upsell(dialect, queried_product, upsells)

        # ── Purchase request — full order summary ─────────────────────────
        if intent == "purchase_request" and ops_data.get("order_total"):
            order_data = {
                "product_name_ar":  ops_data.get("product_name_ar", ""),
                "quantity":         ops_data.get("quantity", 1),
                "product_total_sar": ops_data.get("price", 0) * ops_data.get("quantity", 1),
                "shipping_cost_sar": ops_data.get("shipping_cost", 0),
                "grand_total_sar":  ops_data.get("order_total", 0),
                "delivery_days":    ops_data.get("delivery_days", 0),
                "city":             ops_data.get("city", ""),
                "free_shipping":    ops_data.get("free_shipping", False),
            }
            return format_order_total(dialect, order_data)

        # ── Default: price + shipping ─────────────────────────────────────
        return format_product_response(dialect, product_data, shipping_data)

    # ── TTS helper ──────────────────────────────────────────────────────────

    def _speak(self, text: str) -> None:
        """
        Optionally synthesize text to speech when tts_enabled is True.

        Saves the MP3 to dukan_agent/voice/output/ and attempts playback.
        Sets self._last_audio_path so callers can access the file path.
        """
        if not self.tts_enabled:
            return
        result = synthesize_and_play(text, dialect=self.current_dialect)
        self._last_audio_path = result.get("file_path")

    # ── Vision: image-based product inquiry ─────────────────────────────────

    def process_image_message(
        self,
        image_path: str,
        user_text: str = "",
        user_id: str | None = None,
    ) -> dict[str, Any]:
        """
        Handle a multimodal (image + optional text) product inquiry.

        The image is sent to Gemini 2.5 Flash for product identification.
        The matched product is then looked up in inventory and a
        dialect-appropriate response is returned.

        Args:
            image_path: Path to the product image file.
            user_text: Optional accompanying text from the user.
            user_id: If provided, overrides the agent's user_id for memory.

        Returns:
            Dict with:
                - response: str  — natural language reply in current dialect
                - vision_result: dict — full Gemini vision output
                - audio_path: str | None — path to TTS audio (if tts_enabled)
        """
        from pathlib import Path as _Path

        # Security: sanitize any accompanying text
        if user_text:
            check = sanitize_input(user_text)
            if not check.is_safe:
                response = get_security_alert_message(check, self.current_dialect)
                self._speak(response)
                return {
                    "response": response,
                    "vision_result": None,
                    "audio_path": self._last_audio_path,
                }

        # Run Gemini vision analysis
        vision_result = identify_product_from_image(image_path)

        # Format dialect-aware response
        response = format_vision_response(vision_result, dialect=self.current_dialect)

        # Combine with any user text context if provided
        if user_text and not vision_result.get("error"):
            context_prefix = {
                "saudi": f'بالنسبة لسؤالك "{user_text}" — ',
                "egyptian": f'بخصوص سؤالك "{user_text}" — ',
                "emirati": f'بخصوص سؤالك "{user_text}" — ',
            }
            prefix = context_prefix.get(self.current_dialect, "")
            if prefix:
                response = prefix + response

        # Save to memory
        img_label = f"[صورة: {_Path(image_path).name}]"
        self.memory.save_user_turn(
            img_label + (f" {mask_pii(user_text)}" if user_text else ""),
            dialect=self.current_dialect,
            intent="vision_inquiry",
        )
        self.memory.save_assistant_turn(response, dialect=self.current_dialect)

        if vision_result.get("inventory"):
            inv = vision_result["inventory"]
            self.memory.record_product(
                product_name_ar=inv.get("product_name_ar", ""),
                product_name_en=inv.get("product_name_en"),
                price_sar=inv.get("price_sar"),
                interaction="inquiry",
                dialect=self.current_dialect,
            )

        # Optional TTS
        self._speak(response)

        return {
            "response": response,
            "vision_result": vision_result,
            "audio_path": self._last_audio_path,
        }
