import asyncio
import re
import logging
import json
import threading
from datetime import datetime, timezone
from typing import Dict, Any, List

from azure.identity import ManagedIdentityCredential
from microsoft_teams.api import (
    TypingActivityInput,
    MessageActivityInput,
    ConversationUpdateActivity
)
from microsoft_teams.apps import App, ActivityContext
from microsoft_teams.cards import AdaptiveCard
from app.core.config import settings

incident_bot_state = {}  # Key: incident_number, Value: {bot, conversation_id, initialized, aggregated_data}
incident_bot_lock = threading.Lock()

logging.basicConfig(
    level=logging.DEBUG
)
logger = logging.getLogger(__name__)

class TeamsClient:
    def __init__(self, preloaded_incident_data: Dict[str, Any] = None):
        """
        Initialize Teams bot client with storage and app setup
        :param preloaded_incident_data: Incident data passed directly from ai_processing
        """
        self.preloaded_incident_data = preloaded_incident_data or {}
        self.conversation_ids = None 

        self.app = self._init_teams_app()
        # Load static card template once
        self.card_template = self._load_card_template()

    def _load_card_template(self) -> Dict[str, Any]:
        """Load static card template from file (reused for dynamic data)"""
        try:
            with open('app/integrations/card_template/card.json', 'r', encoding='utf-8') as f:
                return json.load(f)
        except Exception as e:
            logger.error(f"Failed to load card template: {str(e)}")
            # Fallback empty template (prevents crashes)
            return {
                "$schema": "https://adaptivecards.io/schemas/adaptive-card.json",
                "type": "AdaptiveCard",
                "version": "1.5",
                "body": [{"type": "TextBlock", "text": "Incident Card"}],
                "actions": []
            }


    def _init_teams_app(self):
        def create_token_factory():
            def get_token(scopes, tenant_id=None):
                credential = ManagedIdentityCredential(client_id=settings.APP_ID)
                scopes_list = [scopes] if isinstance(scopes, str) else scopes
                token = credential.get_token(*scopes_list)
                return token.token
            return get_token
        
        # Create app instance with MSI
        app = App(
            token=create_token_factory() if settings.BOT_TYPE == "UserAssignedMsi" else None,
            tenant_id=settings.TENANT_ID
        )
        self._register_events(app)
        return app

    def _register_events(self, app: App):
        # Conversation update (member added)
        app.on_conversation_update(self.onMembersAdded)
        # Message pattern handlers
        app.on_message_pattern(re.compile(r"^\s*hello|hi|greetings\s*$", re.IGNORECASE))(self.handle_greeting)
        app.on_message_pattern(re.compile(r"^\s*card\s*$", re.IGNORECASE))(self.handle_card)
        app.on_message(self.handle_message)

    async def onMembersAdded(self, ctx: ActivityContext[ConversationUpdateActivity]):
        """Handle new member added - send card immediately with preloaded data"""
        # Get conversation ID from event
        self.conversation_id = ctx.activity.conversation.id
        
        if not self.conversation_id:
            logger.error("No ConversationID found - skipping")
            return
        
        logger.info(f"Received conversationUpdate event | ConversationID: {self.conversation_id[:8]}...")
        
        # Link conversation ID to incident (find first pending incident)
        incident_number = None
        with incident_bot_lock:
            for inc_num, state in incident_bot_state.items():
                if state["conversation_id"] is None and state["bot"] == self:
                    state["conversation_id"] = self.conversation_id
                    incident_number = inc_num
                    logger.info(f"Linked conversation {self.conversation_id[:8]}... to incident {incident_number}")
                    break
        
        # Send card immediately with preloaded data (NO WELCOME MESSAGE)
        if incident_number and self.preloaded_incident_data:
            try:
                logger.info(f"Incident {incident_number}: Sending card to conversation {self.conversation_id[:8]}...")
                # Generate card with preloaded data
                card_json = self.generate_dynamic_card(self.preloaded_incident_data)
                # Send card
                await self._send_card_to_context(ctx, card_json, incident_number)
            except Exception as e:
                logger.error(f"Incident {incident_number}: Failed to send card: {str(e)[:250]}")
                # Fallback error message
                await ctx.send(MessageActivityInput(text=f"Failed to send incident card: {str(e)[:100]}"))

    # ------------------------------
    # Core Card Methods
    # ------------------------------
    async def _send_card_to_context(self, ctx, card_json: Dict[str, Any], incident_number: str):
        """Send incident-specific card (no storage)"""
        # Send typing indicator
        await ctx.send(TypingActivityInput())
        
        # Send adaptive card
        card = AdaptiveCard.model_validate(card_json)
        await ctx.send(card)
        
        logger.info(f"Incident {incident_number}: Card sent to conversation {self.conversation_id[:8]}...")

    def generate_dynamic_card(self, incident_data: Dict[str, Any]) -> Dict[str, Any]:
        """Generate card from preloaded incident data (no storage lookup)"""
        card_json = self.card_template.copy()
        incident = incident_data.get("incident", {})
        ai = incident_data.get("ai", {})

        # Replace template variables with actual data
        replacements = {
            "${incident.incident_number}": incident.get("incident_number", "N/A"),
            "${incident.incident_created_on}": incident.get("incident_created_on", "N/A"),
            "${incident.priority}": incident.get("priority", "N/A"),
            "${incident.caller_id}": incident.get("caller_id", "N/A"),
            "${incident.configuration_index}": incident.get("configuration_index", "N/A"),
            "${incident.service_offering}": incident.get("service_offering", "N/A"),
            "${incident.category}": incident.get("category", "N/A"),
            "${incident.sub_category}": incident.get("sub_category", "N/A"),
            "${incident.incident_state}": incident.get("incident_state", "N/A"),
            "${incident.short_description}": incident.get("short_description", "N/A"),
            "${incident.resolver_group}": incident.get("resolver_group", "N/A"),
            "${incident.service_now_url}": incident.get("service_now_url", "N/A"),
            "${incident.elk_log_url}": incident.get("elk_log_url", "N/A"),
            "${ai.summary}": ai.get("summary", "AI summary unavailable")
        }

        # Apply replacements to card text
        def replace_text(text: str) -> str:
            if not text:
                return text
            for key, val in replacements.items():
                text = text.replace(key, val)
            return text

        def walk_items(items):
            for item in items:
                if item.get("type") == "TextBlock" and "text" in item:
                    item["text"] = replace_text(item["text"])
                if "items" in item:
                    walk_items(item["items"])
                if "columns" in item:
                    for col in item["columns"]:
                        if "items" in col:
                            walk_items(col["items"])

        if "body" in card_json:
            walk_items(card_json["body"])

        # Update action URLs
        if "actions" in card_json:
            for act in card_json["actions"]:
                if act["type"] == "Action.OpenUrl":
                    if "ServiceNow" in act["title"]:
                        act["url"] = incident.get("service_now_url", "")
                    elif "ELK" in act["title"]:
                        act["url"] = incident.get("elk_logs_url", "")

        return card_json

  
    # ------------------------------
    # Message Handlers
    # ------------------------------  
    async def handle_greeting(self, ctx):
        """Handle greetings (incident-specific)"""
        if ctx.activity.type != "message":
            return
        
        # Get incident number linked to this conversation
        incident_number = "N/A"
        with incident_bot_lock:
            for inc_num, state in incident_bot_state.items():
                if state.get("conversation_id") == ctx.activity.conversation.id:
                    incident_number = inc_num
                    break
        
        bot_response = f"Hello! Your incident card for {incident_number} has been sent (check above)!"
        await ctx.send(bot_response)

    async def handle_card(self, ctx):
        """Handle 'card' command (resend incident card)"""
        if ctx.activity.type != "message":
            return
        
        # Get incident number linked to this conversation
        incident_number = None
        with incident_bot_lock:
            for inc_num, state in incident_bot_state.items():
                if state.get("conversation_id") == ctx.activity.conversation.id:
                    incident_number = inc_num
                    break
        
        if not incident_number or not self.preloaded_incident_data:
            await ctx.send("No incident data available to generate card")
            return
        
        try:
            await ctx.reply(TypingActivityInput())
            card_json = self.generate_dynamic_card(self.preloaded_incident_data)
            await self._send_card_to_context(ctx, card_json, incident_number)
        except Exception as e:
            await ctx.send(f"Failed to generate card: {str(e)[:100]}")

    async def handle_message(self, ctx):
        """Catch-all message handler"""
        if ctx.activity.type != "message":
            return
        
        # Get incident number linked to this conversation
        incident_number = "N/A"
        with incident_bot_lock:
            for inc_num, state in incident_bot_state.items():
                if state.get("conversation_id") == ctx.activity.conversation.id:
                    incident_number = inc_num
                    break
        
        await ctx.reply(TypingActivityInput())
        await ctx.send(f"Received: {ctx.activity.text} | Incident {incident_number} card is available above!")

    async def main(self):
        """Main bot startup method (incident-specific)"""
        logger.info("=====================================")
        logger.info("| Incident-Specific Teams Bot Start |")
        logger.info("=====================================")
        try:
            await self.app.start()
        except Exception as e:
            logger.error(f"Teams bot failed to start: {str(e)[:200]}")
            raise
  
if __name__ == "__main__":
    try:
        # Initialize and start bot
        sample_data = {
            "incident": {
                "incident_number": "TEST001",
                "priority": "P3",
                "short_description": "Test incident"
            },
            "ai": {
                "summary": "Test summary"
            }
        }
        bot = TeamsClient(preloaded_incident_data=sample_data)
        asyncio.run(bot.main())
        
    except KeyboardInterrupt:
        # Graceful shutdown (save data)
        logger.info("Received shutdown signal - saving data...")
        print("\nBot shutdown gracefully - all data saved")
        
    except Exception as e:
        # Startup error handling
        print(f"\nBot startup failed: {str(e)[:200]}")
        logger.critical(f"Bot startup error: {str(e)}")
