from app.db.incident_repository import IncidentRepository
from app.integrations.ai_studio_client import AIStudioClient
from app.integrations.teams_client import TeamsClient, incident_bot_state, incident_bot_lock
from app.core.config import settings
import logging
from typing import Optional, Any, Dict
from datetime import datetime
import json
import asyncio
import socket
import time
import uuid

logger = logging.getLogger(__name__)

def is_bot_port_open(port: int = 3978) -> bool:
    """Check if Teams bot port is open (thread-safe)"""
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            return s.connect_ex(("localhost", port)) == 0
    except Exception as e:
        logger.error(f"Error checking bot port {port}: {str(e)[:200]}")
        return False

async def initialize_incident_bot(incident_number: str, aggregated_data: Dict[str, Any]):
    """Initialize bot with preloaded incident data"""
    with incident_bot_lock:
        # Check if bot already exists for this incident
        if incident_number in incident_bot_state:
            logger.info(f"Bot already initialized for incident {incident_number}")
            return incident_bot_state[incident_number]["bot"]
        
        # Step 1: Create bot instance WITH PRELOADED incident data
        logger.info(f"Creating dedicated bot for incident {incident_number} (preloading data)")
        bot = TeamsClient(preloaded_incident_data=aggregated_data)
        
        # Step 2: Store incident state (in-memory only)
        incident_bot_state[incident_number] = {
            "bot": bot,
            "conversation_id": None,
            "initialized": asyncio.Event(),
            "aggregated_data": aggregated_data
        }
        
        # Step 3: Start bot in background (non-blocking)
        async def start_bot_async():
            try:
                await bot.main()
            except Exception as e:
                logger.error(f"Bot startup failed for incident {incident_number}: {str(e)[:200]}", exc_info=True)
                incident_bot_state[incident_number]["initialized"].set()
        
        # Run bot in separate task
        asyncio.create_task(start_bot_async())
        
        # Step 4: Wait for bot port to open (max 60s)
        start_time = time.time()
        while not is_bot_port_open(3978) and (time.time() - start_time) < 60:
            await asyncio.sleep(1)
            logger.info(f"Incident {incident_number}: Waiting for bot port 3978 (elapsed: {time.time()-start_time:.1f}s)")
        
        if not is_bot_port_open(3978):
            raise TimeoutError(f"Incident {incident_number}: Bot port 3978 not open after 60 seconds")
        
        # Step 5: Mark bot as initialized
        incident_bot_state[incident_number]["initialized"].set()
        logger.info(f"Dedicated bot initialized for incident {incident_number} (data preloaded)")
        return bot
    
async def process_ai_analysis(
    incident_number: str,
    sys_id: str,
    sn_payload: Dict[str, Any],
    repository: IncidentRepository,
    ai_client: AIStudioClient
):
    """
    Process AI analysis for an incident asynchronously  (triggered by /alert API)
    This runs in the background without blocking the HTTP request
    Background Task:
    - Validate incident
    - Transform payload for AI Studio
    - Store transformed payload (AI Studio request payload) in MongoDB
    - Call AI Studio API (3 retries)
    - Store AI Studio response in MongoDB
    - Validate AI response + update MongoDB
    - Create aggregated data (with correct incident_number/sys_id)
    - Initialize bot WITH PRELOADED incident data
    - WAIT for conversation ID (from onMembersAdded)
    - CONFIRM card sent to this conversation ID
    """

    try:
        # Retrieve incident data
        incident = await repository.get_incident(incident_number, sys_id)
        if not incident:
            logger.error(f"Incident {incident_number} and sys_id {sys_id} not found")
        
        # Log the start of AI processing
        logger.info(
            f"Starting background processing for incident_number {incident_number} and sys_id {sys_id}",
            extra={"type": "Audit"})
        
        # Forward to AI Studio for analysis (asynchronous)
        # This would typically involve:
        # 1. Preparing the payload for AI Studio
        # 2. Making asynchronous HTTP call to AI Studio
        # 3. Recording the transaction in Cosmos DB
        
        ai_studio_payload = _transform_for_ai_studio(sn_payload)
        logger.info(
            f"Transformed payload for AI Studio | incident_number={incident_number} and sys_id {sys_id} | payload:{ai_studio_payload}",
            extra={"type": "Audit"}
        )
        # Call AI Studio - retry logic is handled in ai_studio_client.py
        ai_response = None
        try:
            # Add AI Studio object to the array before making the call
            current_time = datetime.now().replace(tzinfo=None)
            
            ai_studio_object = {
                "request_payload": ai_studio_payload,
                "response_payload": None,
                "createdAt": current_time,
                "aiStudio_status": "requested"
            }
                
            # Only update MongoDB if logging is enabled
            if settings.ENABLE_DATABASE_TRANSACTION:
                await repository.update_incident(
                    incident_number=incident_number,
                    sys_id=sys_id,
                    push={"aiStudio": ai_studio_object},  # Push new entry
                    set={  # Update status fields
                        "status": "AI_STUDIO_REQUESTED",
                        "updatedAt": datetime.now().replace(tzinfo=None)
                    }
                    )

                logger.info(
                    f"AI Studio object added to array in MongoDB | incident_number {incident_number} and sys_id {sys_id}",
                    extra={"type": "Audit"}
                )
            
            # Call AI Studio - retries are handled by the client
            ai_response = await ai_client.analyze_incident(ai_studio_payload, incident_number, sys_id, repository)
        except Exception as e:
            error_msg = str(e)[:200]
            logger.warning(f"AI Studio call failed for incident {incident_number} and sys_id {sys_id}: {error_msg}")
            
        # Aggregate data of servicenow payload and ai studio response
        aggregated_data = _aggregate_incident_data(sn_payload, ai_response)
        logger.info(
            f"Aggregated dynamic data | incident_number={incident_number} and sys_id {sys_id} | {aggregated_data}",
            extra={"type": "Audit"}
        )

        logger.info(f"Incident {incident_number} and sys_id {sys_id} : Initializing bot with preloaded data")
        bot = await initialize_incident_bot(incident_number, aggregated_data)
        
        logger.info(f"Incident {incident_number} and sys_id {sys_id}: Waiting for conversation ID (from onMembersAdded)")
        start_time = time.time()
        conversation_id = None

        # Wait up to 30 seconds for conversation ID (reduced from 2 minutes to prevent indefinite hang)
        max_wait_time = 30
        while (time.time() - start_time) < max_wait_time:
            with incident_bot_lock:
                conversation_id = incident_bot_state[incident_number].get("conversation_id")
            
            if conversation_id:
                logger.info(f"Incident {incident_number}: Found conversation ID: {conversation_id[:8]}...")
                        # Create Teams entry
                teams_object = {
                    "request_payload": aggregated_data,
                    "response_payload": None,
                    "conversation_id": conversation_id,
                    "createdAt": datetime.now().replace(tzinfo=None),
                    "teams_status": "requested"
                }

                # Push Teams entry (split push/set)
                # Only update MongoDB if logging is enabled
                if settings.ENABLE_DATABASE_TRANSACTION:
                    await repository.update_incident(
                        incident_number=incident_number,
                        sys_id=sys_id,
                        push={"teams": teams_object},  # Push to teams array
                        set={  # Update status
                            "status": "TEAMS_REQUESTED"
                        }
                    )
                break
            
            await asyncio.sleep(1)
        
        # if not conversation_id:
        #     logger.warning(f"Incident {incident_number}: No conversation ID created after {max_wait_time} seconds - continuing without Teams integration")
        #     # Continue processing without Teams integration instead of failing
        #     conversation_id = None


        # # Create Teams entry
        # teams_status = "success" if conversation_id else "failed"
        # teams_object = {
        #     "request_payload": aggregated_data,
        #     "response_payload": None,
        #     "conversation_id": conversation_id,
        #     "createdAt": datetime.now().replace(tzinfo=None),
        #     "teams_status": teams_status
        # }

        # # Push Teams entry (split push/set)
        # await repository.update_incident(
        #     incident_number=incident_number,
        #     sys_id=sys_id,
        #     push=None, 
        #     set={  # Update status
        #         "status": "TEAMS_SUCCEEDED" if conversation_id else "TEAMS_FAILED"
        #     }
        # )
        logger.info(f"Successfully processed incident {incident_number} - data stored for Teams")

    except Exception as e:
        # Update incident status (failure)
        error_msg = f"Failed to process incident {incident_number}: {str(e)[:200]}"
        logger.error(error_msg, exc_info=True)
        try:
            # Only update MongoDB if logging is enabled
            if settings.ENABLE_DATABASE_TRANSACTION:
                await repository.update_incident(
                    incident_number=incident_number,
                    sys_id=sys_id,
                    push=None,
                    set={"status": "AI_STUDIO_FAILED"}
                )
        except Exception as e2:
            logger.error(f"Failed to update incident status: {str(e2)[:200]}")


#Helper Function
def _transform_for_ai_studio(sn_payload: Dict[str, Any]) -> Dict[str, Any]:
    """Transform ServiceNow payload for AI Studio"""    
    
    data = {      
            "request_id": str(uuid.uuid4()),  
            "request_timestamp": datetime.now().strftime("%Y-%m-%dT%H:%M:%S"),
            "source_system": "AIOPs",
            "target_system": "AI Studio",
            "environment": "DEV",
            "incident_number": sn_payload.get("incident_number", "").strip(),
            "incident_sys_id": sn_payload.get("incident_sys_id", "").strip(),
            "incident_created_on": sn_payload.get("incident_created_on", "").strip(),
            "service_offering": sn_payload.get("service_offering", "").strip(),
            "caller_id": sn_payload.get("caller_id", "").strip(),
            "category": sn_payload.get("category", "").strip(),
            "sub_category": sn_payload.get("sub_category", "").strip(),
            "configuration_index": sn_payload.get("configuration_index", "").strip(),
            "service_name": sn_payload.get("service_name", "").strip(),
            "short_description": sn_payload.get("short_description", "").strip(),
            "incident_description": sn_payload.get("incident_description", "").strip(),
            "elk_logs_url": sn_payload.get("links","{}").get("elk_logs_url", "").strip()
    }
    
    json_string = json.dumps(data)

    payload = {
        "message" : json_string,
        "workflow_id": settings.AI_STUDIO_WORKFLOW_ID
    }

    return payload

def _aggregate_incident_data(sn_payload: Dict[str, Any], ai_response: Dict[str, Any]) -> Dict[str, Any]:
    """
    Aggregate ServiceNow + AI Studio data
    """
    ai_data = {
        "ai": {
            "summary": ""
        }
    }

    # Handle different AI response formats
    if ai_response is None:
        ai_data["ai"]["summary"] = "AI summary not available"
    elif 'structured_response' in ai_response and isinstance(ai_response['structured_response'], dict):
        # Direct access to ai_incident_summarization field from structured_response
        summary = ai_response['structured_response'].get("ai_incident_summarization", "")
        if isinstance(summary, str) and summary.strip():
            ai_data["ai"]["summary"] = summary.strip()
        else:
            # Fallback to content field if structured_response is malformed
            content = ai_response.get('content', '')
            if isinstance(content, str) and content.strip():
                ai_data["ai"]["summary"] = content.strip()
            else:
                ai_data["ai"]["summary"] = "AI summary not available"
    elif 'content' in ai_response and isinstance(ai_response['content'], str):
        # Handle case where the entire response might be in content field
        content = ai_response['content']
        # Try to parse JSON if content is JSON-formatted
        if content.startswith('{') or content.startswith('```json'):
            try:
                # Remove markdown code block if present
                if content.startswith('```json'):
                    import re
                    json_match = re.search(r'```json\s*(\{.*?\})\s*```', content, re.DOTALL)
                    if json_match:
                        content = json_match.group(1)
                parsed = json.loads(content)
                summary = parsed.get("ai_incident_summarization", "")
                if isinstance(summary, str) and summary.strip():
                    ai_data["ai"]["summary"] = summary.strip()
                else:
                    ai_data["ai"]["summary"] = "AI summary not available"
            except Exception:
                ai_data["ai"]["summary"] = content.strip() if content.strip() else "AI summary not available"
        else:
            ai_data["ai"]["summary"] = content.strip() if content.strip() else "AI summary not available"
    else:
        ai_data["ai"]["summary"] = "AI summary not available"

    sn_data = {
        "incident": {
            "incident_number": sn_payload.get("incident_number", "").strip(),
            "incident_state": sn_payload.get("incident_state", "").strip(),
            "incident_sys_id": sn_payload.get("incident_sys_id", "").strip(),
            "incident_created_on": sn_payload.get("incident_created_on", "").strip(),
            "service_offering": sn_payload.get("service_offering","").strip(),
            "category": sn_payload.get("category", "").strip(),
            "sub_category": sn_payload.get("sub_category", "").strip(),
            "configuration_index": sn_payload.get("configuration_index", "").strip(),
            "resolver_group": sn_payload.get("resolver_group", "").strip(),
            "channel":sn_payload.get("channel", "").strip(),
            "priority": sn_payload.get("priority", "").strip(),
            "short_description": sn_payload.get("short_description", "").strip(),
            "incident_description": sn_payload.get("incident_description", "").strip(),
            "caller_id": sn_payload.get("caller_id", "").strip(),
            "service_now_url": sn_payload.get("links",{}).get("service_now_url", "").strip(),
            "elk_logs_url": sn_payload.get("links",{}).get("elk_logs_url", "").strip()
        }
    }
    
    return {**sn_data, **ai_data}
