import asyncio
import re
import logging
import json
from datetime import datetime
from typing import Dict, Any, List

from azure.identity import ManagedIdentityCredential
from microsoft_teams.api import (
    TypingActivityInput,
    MessageActivityInput,
    ConversationUpdateActivity
)
from microsoft_teams.apps import App, ActivityContext
from microsoft_teams.cards import AdaptiveCard
from app.integrations.card_helper import AdaptiveCardHelper
import os
from dotenv import load_dotenv

load_dotenv()

class Config:
    """Bot Configuration"""
    APP_ID = os.environ.get("CLIENT_ID", "")
    APP_PASSWORD = os.environ.get("CLIENT_SECRET", "")
    APP_TYPE = os.environ.get("BOT_TYPE", "")
    APP_TENANTID = os.environ.get("TENANT_ID", "abcd2123")


#from ai_agent_integration import invoke_ai_agent, process_agent_response

STORAGE_FILE = "conversation_ids_storage.json"
conversation_ids: List[str] = []  # Simple list of valid conversation IDs

logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s")
logger = logging.getLogger(__name__)

config = Config()
CONVERSATION_HISTORY_FILE = "conversation_history.json"
card_content_store: Dict[str, str] = {}

conversation_history: Dict[str, List[Dict[str, str]]] = {}

class TeamsClient:

    def load_conversation_ids() -> None:
        """Load stored conversation IDs for proactive messaging"""
        global conversation_ids
        try:
            with open(STORAGE_FILE, "r", encoding="utf-8") as f:
                conversation_ids = json.load(f)
            logger.info(f"Loaded stored conversation IDs: {len(conversation_ids)} total")
        except FileNotFoundError:
            logger.info("No conversation ID storage file found - initializing empty list")
            conversation_ids = []
        except Exception as e:
            logger.error(f"Failed to load conversation IDs: {str(e)[:200]}")
            conversation_ids = []

    def save_conversation_ids() -> None:
        """Save conversation IDs to file (persist for future proactive messages)"""
        try:
            with open(STORAGE_FILE, "w", encoding="utf-8") as f:
                json.dump(conversation_ids, f, indent=2)
            logger.debug(f"Conversation IDs saved - total: {len(conversation_ids)}")
        except Exception as e:
            logger.error(f"Failed to save conversation IDs: {str(e)[:200]}")

    def load_conversation_history() -> None:
        try:
            with open(CONVERSATION_HISTORY_FILE, "r", encoding="utf-8") as f:
                global conversation_history
                conversation_history = json.load(f)
            logger.info(f"Loaded conversation history ({len(conversation_history)} chats)")
        except FileNotFoundError:
            logger.info("No conversation history file found")
        except Exception as e:
            logger.error(f"Failed to load history: {str(e)[:200]}")

    def save_conversation_history() -> None:
        try:
            with open(CONVERSATION_HISTORY_FILE, "w", encoding="utf-8") as f:
                json.dump(conversation_history, f, indent=2, ensure_ascii=False)
        except Exception as e:
            logger.error(f"Failed to save history: {str(e)[:200]}")

    def add_message_to_history(self,conversation_id: str, role: str, content: str) -> None:
        if conversation_id not in conversation_history:
            conversation_history[conversation_id] = []
        conversation_history[conversation_id].append({
            "role": role,
            "content": content.strip(),
            "timestamp": datetime.utcnow().isoformat() + "Z"
        })
        self.save_conversation_history()

    load_conversation_history()
    load_conversation_ids()

    def create_token_factory():
        def get_token(scopes, tenant_id=None):
            credential = ManagedIdentityCredential(client_id=config.APP_ID)
            scopes_list = [scopes] if isinstance(scopes, str) else scopes
            token = credential.get_token(*scopes_list)
            return token.token
        return get_token

    app = App(
        token=create_token_factory() if config.APP_TYPE == "UserAssignedMsi" else None,
        tenant_id=getattr(config, "APP_TENANTID", None)
    )

    def extract_card_text_content(card_json: Dict[str, Any]) -> str:
        content_parts = []
        body = card_json.get("body", [])
        def process_items(items):
            for item in items:
                if item.get("type") == "TextBlock":
                    text = item.get("text", "")
                    if text:
                        content_parts.append(text)
                elif item.get("type") == "Container" and "items" in item:
                    process_items(item["items"])
                elif item.get("type") == "ColumnSet" and "columns" in item:
                    for column in item["columns"]:
                        if "items" in column:
                            process_items(column["items"])
        process_items(body)
        return "\n\n".join(content_parts)

    # Welcome Message With Card
    @app.on_conversation_update
    async def onMembersAdded(self,ctx: ActivityContext[ConversationUpdateActivity]):
        activity = ctx.activity

        conversation_id = activity.conversation.id
        if not conversation_id:
            logger.error("No ConversationID found in conversationUpdate activity - skipping welcome message")
            return

        logger.info(f"Received conversationUpdate event | ConversationID: {conversation_id} (matches playground telemetry)")

        if conversation_id not in conversation_ids:
            conversation_ids.append(conversation_id)
            self.save_conversation_ids()
            logger.info(f"Stored new ConversationID: {conversation_id[:8]}... (for proactive messaging)")

        try:
            helper = AdaptiveCardHelper(
                template_path='src/card_template/card.json',
                data_path='src/card_template/card.data.json'
            )
            card_json = helper.generate_card()

            full_content = self.extract_card_text_content(card_json)

            card_content_store[conversation_id] = full_content

    
            card = AdaptiveCard.model_validate(card_json)

            await ctx.send(card)

            welcome_log_msg = f"Welcome card sent! Card content:\n{full_content}"
            self.add_message_to_history(conversation_id, "bot", welcome_log_msg)
            logger.info(f"Welcome card sent to ConversationID: {conversation_id[:8]}...")

        except Exception as e:

            fallback_msg = "Welcome! We encountered an issue loading the incident card, please type `card` to try again."
            await ctx.send(MessageActivityInput(text=fallback_msg))
            logger.error(f"Failed to generate/send welcome card: {str(e)[:250]}")


    @app.on_message_pattern(re.compile(r"^\s*hello|hi|greetings\s*$", re.IGNORECASE))
    async def handle_greeting(self,ctx) -> None:
        if ctx.activity.type not in ["message", "invoke"]:
            return
        conversation_id = ctx.activity.conversation.id
        user_message = ctx.activity.text.strip()
        bot_response = "Hello! How can I assist you today?\nType `card` to view the incident card!"

        self.add_message_to_history(conversation_id, "user", user_message)
        self.add_message_to_history(conversation_id, "bot", bot_response)
        await ctx.send(bot_response)

    @app.on_message_pattern(re.compile(r"^\s*card\s*$", re.IGNORECASE))
    async def handle_card(self,ctx) -> None:
        if ctx.activity.type not in ["message", "invoke"]:
            return
        conversation_id = ctx.activity.conversation.id
        user_message = ctx.activity.text.strip()

        self.add_message_to_history(conversation_id, "user", user_message)
        try:
            await ctx.reply(TypingActivityInput())
            helper = AdaptiveCardHelper(
                template_path='src/card_template/card.json',
                data_path='src/card_template/card.data.json'
            )
            card_json = helper.generate_card()
            full_content = self.extract_card_text_content(card_json)
            card_content_store[conversation_id] = full_content
            card = AdaptiveCard.model_validate(card_json)

            bot_response = full_content
            self.add_message_to_history(conversation_id, "bot", bot_response)
            await ctx.send(card)
        except Exception as e:
            error_msg = f"Card generation error: {str(e)[:200]}"
            logger.error(error_msg)
            self.add_message_to_history(conversation_id, "bot", error_msg)
            await ctx.send(error_msg)

    @app.on_message
    async def handle_message(self,ctx) -> None:
        if ctx.activity.type not in ["message", "invoke"]:
            return
        conversation_id = ctx.activity.conversation.id
        user_message = ctx.activity.text.strip()

        self.add_message_to_history(conversation_id, "user", user_message)
        await ctx.reply(TypingActivityInput())

        user_id = ctx.activity.from_.id
        timestamp = ctx.activity.timestamp.isoformat() if ctx.activity.timestamp else ""
        agent_context = {
            "teams_user_id": user_id,
            "conversation_id": conversation_id,
            "bot_platform": "microsoft_teams",
            "timestamp": timestamp
        }

        try:
            ai_agent_resp = await self.invoke_ai_agent(
                user_query=user_message,
                user_context=agent_context
            )
            processed_response = await self.process_agent_response(
                agent_resp=ai_agent_resp,
                original_query=user_message
            )
            self.add_message_to_history(conversation_id, "bot", processed_response)
            await ctx.send(processed_response)
        except Exception as e:
            error_msg = f"Query processing error: {str(e)[:200]}"
            logger.error(error_msg)
            self.add_message_to_history(conversation_id, "bot", error_msg)
            await ctx.send(error_msg)

    # ------------------------------
    # Simplified Proactive Message Function (Only ConversationID)
    # Reuse this to send proactive messages
    # ------------------------------
    async def send_proactive_message(self,conversation_id: str, message: str):
        """Simplified proactive message: only needs a ConversationID (no AAD ID)"""
        if conversation_id not in conversation_ids:
            logger.warning(f"ConversationID {conversation_id[:8]}... not found in storage - cannot send proactive message")
            return
        try:
            await self.app.send(conversation_id, MessageActivityInput(text=message))
            self.add_message_to_history(conversation_id, "bot", message)
            logger.info(f"Proactive message sent to {conversation_id[:8]}...")
        except Exception as e:
            logger.error(f"Proactive message failed for {conversation_id[:8]}...: {str(e)[:250]}")
    
    async def main():
        logger.info(f"Bot starting | Listening for events (conversationUpdate/messages) on port 3978")
        await app.start()

if __name__ == "__main__":
    try:
        asyncio.run(TeamsClient.main())
    except KeyboardInterrupt:
        print(f"\nBot shutdown gracefully - all data saved")
    except Exception as e:
        print(f"\nBot startup error: {str(e)[:200]}")