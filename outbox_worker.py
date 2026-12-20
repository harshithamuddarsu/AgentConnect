import json
import time
from datetime import datetime, timedelta, timezone

from database import SessionLocal
import models

from vector_store import (
    store_agent_interests,
    delete_agent_interests
)


POLL_INTERVAL = 5
MAX_RETRIES = 5
BASE_RETRY_DELAY = 10



def process_outbox(agent_id: int = None):
    """Process pending Outbox operations in ID order."""

    db = SessionLocal()

    try:
        # Get the current time
        now = datetime.now(timezone.utc)

        # Get operations that haven't reached the retry limit
        operations = (
            db.query(models.Outbox)
            .filter(
                models.Outbox.status != "completed",
                models.Outbox.retry_count < MAX_RETRIES
            )
            .order_by(models.Outbox.id.asc())
            .all()
        )

        # Select operations whose retry time has arrived
        eligible_operations = []

        for operation in operations:
            retry_time = operation.next_retry_at

            if retry_time is None:
                eligible_operations.append(operation)
                continue

            # SQLite may return datetime without timezone information.
            # Treat such values as UTC.
            if retry_time.tzinfo is None:
                retry_time = retry_time.replace(tzinfo=timezone.utc)

            if retry_time <= now:
                eligible_operations.append(operation)

        operations = eligible_operations

        # Process only one agent's operations if an ID is provided.
        if agent_id is not None:
            operations = [
                operation for operation in operations
                if operation.agent_id == agent_id
            ]

        blocked_agents = set()

        for operation in operations:
            agent_id = operation.agent_id

            # Don't process later operations for an agent
            # if an earlier operation failed.
            if agent_id in blocked_agents:
                continue

            try:
                if operation.operation == "upsert":

                    agent = db.query(models.Agent).filter(
                        models.Agent.id == agent_id
                    ).first()

                    # If the agent has already been deleted,
                    # remove any existing embeddings.
                    if agent is None:
                        delete_agent_interests(agent_id)

                    else:
                        interests = json.loads(
                            agent.interests or "[]"
                        )

                        # Remove outdated embeddings first.
                        delete_agent_interests(agent_id)

                        # Store the latest interests.
                        if interests:
                            store_agent_interests(
                                agent_id=agent_id,
                                interests=interests
                            )

                elif operation.operation == "delete":
                    delete_agent_interests(agent_id)

                else:
                    raise ValueError(
                        f"Unknown operation: {operation.operation}"
                    )

                operation.status = "completed"
                operation.error_message = None
                db.commit()

                print(
                    f"Outbox operation {operation.id} "
                    f"completed for agent {agent_id}"
                )

            except Exception as error:
                db.rollback()

                # Reload the operation after rollback.
                failed_operation = db.query(
                    models.Outbox
                ).filter(
                    models.Outbox.id == operation.id
                ).first()

                if failed_operation:
                    failed_operation.status = "failed"
                    failed_operation.retry_count += 1
                    failed_operation.error_message = str(error)

                    # Calculate the next retry delay
                    retry_delay = BASE_RETRY_DELAY * (
                        2 ** (failed_operation.retry_count - 1)
                    )

                    # Schedule the next retry
                    failed_operation.next_retry_at = (
                        datetime.now(timezone.utc)
                        + timedelta(seconds=retry_delay)
                    )

                    db.commit()

                blocked_agents.add(agent_id)

                print(
                    f"Outbox operation {operation.id} failed: "
                    f"{error}"
                )

    finally:
        db.close()


def run_worker():
    """Continuously check for pending Outbox operations."""

    print("AgentConnect Outbox worker started.")

    while True:
        process_outbox()
        time.sleep(POLL_INTERVAL)


if __name__ == "__main__":
    run_worker()
