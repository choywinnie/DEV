from httpx import AsyncClient, Timeout, TimeoutException, ConnectError
from app.core.config import settings
import logging
from typing import Optional, Tuple, Dict, Any
from datetime import datetime

logger = logging.getLogger(__name__)

class AIStudioClient:
    def __init__(self):
        self.base_url = settings.AI_STUDIO_BASE_URL
        self.headers = {
            "Content-Type": "application/json",
            "x-api-key": settings.AI_STUDIO_API_KEY,
            "x-user-groups": settings.AI_STUDIO_USER_GROUP
        }
        self.timeout = 60
        self.retries = 3

    async def analyze_incident(self, payload: Dict[str, Any], incident_number: str, sys_id: str, repository=None) -> Dict[str, Any]:
        """Send incident data to AI Studio for analysis, record each attempt in MongoDB aiStudio array"""
        retry_attempts = 0
        error_reason = None
        ai_response = None
        last_status_code = None
        final_success = False

        # verify=False fixes SSL certificate verification failure: [SSL: CERTIFICATE_VERIFY_FAILED]
        async with AsyncClient(verify=False, timeout=Timeout(60.0)) as client:
            while retry_attempts < self.retries:
                try:
                    retry_attempts += 1  # Current attempt count (1/2/3)
                    current_attempt_index = retry_attempts - 1  # Corresponding array index (0/1/2)

                    # Execute API request
                    response = await client.post(
                        url = self.base_url,
                        json=payload,
                        headers=self.headers,
                        timeout=self.timeout
                    )
                    last_status_code = response.status_code
                    ai_response = response.json()

                    # Log current attempt
                    logger.info(
                        f"AI Studio call completed | attempt={retry_attempts}, incident_number {incident_number} and sys_id {sys_id}, status_code={response.status_code}",
                        extra={"type": "Audit"}
                    )

                    # Record current attempt to MongoDB
                    if repository:
                        await self._record_attempt_to_mongodb(
                            repository=repository,
                            incident_number=incident_number,
                            sys_id=sys_id,
                            attempt_index=current_attempt_index,
                            attempt_number=retry_attempts,
                            payload=payload,
                            ai_response=ai_response,
                            status_code=last_status_code,
                            error_reason=None
                        )

                    # If successful, mark final success and exit retry loop
                    if last_status_code == 200:
                        final_success = True
                        break

                except TimeoutException as e:
                    error_reason = f"HTTP timeout occurred: {str(e)}"
                    last_status_code = 408  # Use 408 timeout status code

                    # Log failed attempt
                    logger.warning(
                        f"AI Studio call failed | attempt={retry_attempts}, incident_number {incident_number}, sys_id {sys_id}, error={error_reason}",
                        extra={"type": "Access"}
                    )

                    # Record failed attempt to MongoDB
                    if repository:
                        await self._record_attempt_to_mongodb(
                            repository=repository,
                            incident_number=incident_number,
                            sys_id=sys_id,
                            attempt_index=current_attempt_index,
                            attempt_number=retry_attempts,
                            payload=payload,
                            ai_response=None,
                            status_code=last_status_code,
                            error_reason=error_reason
                        )

                except ConnectError as e:
                    error_reason = f"Connection error occurred: {str(e)}"
                    last_status_code = 503  # Use 503 service unavailable status code

                    # Log failed attempt
                    logger.warning(
                        f"AI Studio call failed | attempt={retry_attempts}, incident_number {incident_number}, sys_id {sys_id}, error={error_reason}",
                        extra={"type": "Access"}
                    )

                    # Record failed attempt to MongoDB
                    if repository:
                        await self._record_attempt_to_mongodb(
                            repository=repository,
                            incident_number=incident_number,
                            sys_id=sys_id,
                            attempt_index=current_attempt_index,
                            attempt_number=retry_attempts,
                            payload=payload,
                            ai_response=None,
                            status_code=last_status_code,
                            error_reason=error_reason
                        )

                except Exception as e:
                    error_reason = str(e)
                    last_status_code = None  # Status code is None for other exceptions

                    # Log failed attempt
                    logger.warning(
                        f"AI Studio call failed | attempt={retry_attempts}, incident_number {incident_number}, sys_id {sys_id}, error={error_reason}",
                        extra={"type": "Access"}
                    )

                    # Record failed attempt to MongoDB
                    if repository:
                        await self._record_attempt_to_mongodb(
                            repository=repository,
                            incident_number=incident_number,
                            sys_id=sys_id,
                            attempt_index=current_attempt_index,
                            attempt_number=retry_attempts,
                            payload=payload,
                            ai_response=None,
                            status_code=last_status_code,
                            error_reason=error_reason
                        )

                    # Continue to next retry if attempts remain
                    if retry_attempts < self.retries:
                        continue
                    else:
                        # Final attempt failed - exit loop
                        break

            # Update overall status (only after all attempts complete)
            if repository:
                try:
                    # Set overall status
                    overall_status = "AI_STUDIO_SUCCEEDED" if final_success else "AI_STUDIO_FAILED"
                    await repository.update_incident(
                        incident_number=incident_number,
                        sys_id=sys_id,
                        push=None,
                        set={
                            "status": overall_status,
                            "updatedAt": datetime.now().replace(tzinfo=None)
                        }
                    )
                except Exception as e:
                    logger.error(f"Failed to update overall status in MongoDB: {str(e)[:200]}")

        return ai_response

    async def _record_attempt_to_mongodb(
        self,
        repository,
        incident_number: str,
        sys_id: str,
        attempt_index: int,
        attempt_number: int,
        payload: Optional[Dict],
        ai_response: Optional[Dict],
        status_code: Optional[int],
        error_reason: Optional[str]
    ):
        """Helper function: Record single attempt result to MongoDB"""
        try:
            # Build record data for current attempt
            attempt_record = {
                "request_payload": payload,
                "response_payload": ai_response,
                "createdAt": datetime.now().replace(tzinfo=None),
                "aiStudio_status": "success" if (status_code == 200) else "failed"
            }
            #"attempt_number": attempt_number,

            # Add response or error information
            if status_code == 200 and ai_response:
                attempt_record["response_payload"] = ai_response
            else:
                error_msg = f"AI Studio call failed on attempt {attempt_number}"
                if error_reason:
                    error_msg += f": {error_reason}"
                elif status_code is not None:
                    error_msg += f": Status code {status_code}"
                attempt_record["response_payload"] = {"error": error_msg}

            # 1st attempt: Update array index 0 (set operation)
            # 2nd/3rd attempts: Add to array (push operation)
            if attempt_index == 0:
                # First attempt - update aiStudio.0
                await repository.update_incident(
                    incident_number=incident_number,
                    sys_id=sys_id,
                    push=None,
                    set={
                        f"aiStudio.{attempt_index}": attempt_record
                    }
                )
            else:
                # 2nd/3rd attempts - push to aiStudio array
                await repository.update_incident(
                    incident_number=incident_number,
                    sys_id=sys_id,
                    push={
                        "aiStudio": attempt_record
                    },
                    set=None
                )

            logger.info(
                f"AI Studio attempt {attempt_number} recorded in MongoDB | incident_number {incident_number} and sys_id {sys_id} |status_code = {status_code}",
                extra={"type": "Audit"}
            )

        except Exception as e:
            logger.error(
                f"Failed to record AI Studio attempt {attempt_number} to MongoDB: {str(e)[:200]}",
                extra={"type": "Error"}
            )
