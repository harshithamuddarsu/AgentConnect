import json
from datetime import datetime, timezone, timedelta

from database import SessionLocal
import models

import outbox_worker

from outbox_worker import process_outbox
from vector_store import collection, delete_agent_interests

original_store_agent_interests = outbox_worker.store_agent_interests


def test_process_upsert_operation():
    db = SessionLocal()

    agent = None

    try:
        # Create a test agent
        agent = models.Agent(
            name="Outbox Test Agent",
            description="Testing Outbox synchronization",
            interests=json.dumps([
                "robotics",
                "artificial intelligence"
            ])
        )

        db.add(agent)
        db.flush()

        # Create a pending Outbox operation
        outbox_entry = models.Outbox(
            agent_id=agent.id,
            operation="upsert",
            status="pending"
        )

        db.add(outbox_entry)
        db.commit()

        agent_id = agent.id
        outbox_id = outbox_entry.id

        # Process pending Outbox operations
        process_outbox()

        # Verify the Outbox operation completed
        db.expire_all()

        processed_entry = db.query(
            models.Outbox
        ).filter(
            models.Outbox.id == outbox_id
        ).first()

        assert processed_entry.status == "completed"

        # Verify interests were stored in ChromaDB
        results = collection.get(
            where={"agent_id": agent_id}
        )

        assert len(results["ids"]) == 2

    finally:
        # Clean up test data
        if agent is not None:
            delete_agent_interests(agent.id)

            db.query(models.Outbox).filter(
                models.Outbox.agent_id == agent.id
            ).delete(synchronize_session=False)

            db.delete(agent)
            db.commit()

        db.close()


def test_process_delete_operation():
    db = SessionLocal()

    agent = None

    try:
        # Create a test agent
        agent = models.Agent(
            name="Delete Test Agent",
            description="Testing agent deletion",
            interests=json.dumps([
                "robotics",
                "automation"
            ])
        )

        db.add(agent)
        db.commit()
        db.refresh(agent)

        agent_id = agent.id

        # Store the agent's interests in ChromaDB
        from vector_store import store_agent_interests

        store_agent_interests(
            agent_id=agent_id,
            interests=["robotics", "automation"]
        )

        # Create a pending delete operation
        outbox_entry = models.Outbox(
            agent_id=agent_id,
            operation="delete",
            status="pending"
        )

        db.add(outbox_entry)
        db.commit()
        outbox_id = outbox_entry.id

        # Process the Outbox operation
        process_outbox()

        db.expire_all()

        # Verify operation completed
        processed_entry = db.query(
            models.Outbox
        ).filter(
            models.Outbox.id == outbox_id
        ).first()

        assert processed_entry.status == "completed"

        # Verify embeddings were deleted
        results = collection.get(
            where={"agent_id": agent_id}
        )

        assert len(results["ids"]) == 0

    finally:
        if agent is not None:
            delete_agent_interests(agent.id)

            db.query(models.Outbox).filter(
                models.Outbox.agent_id == agent.id
            ).delete(synchronize_session=False)

            db.delete(agent)
            db.commit()

        db.close()


def test_update_agent_interests():
    db = SessionLocal()
    agent = None

    try:
        # Create an agent with initial interests
        agent = models.Agent(
            name="Interest Update Test Agent",
            description="Testing interest updates",
            interests=json.dumps([
                "robotics",
                "automation"
            ])
        )

        db.add(agent)
        db.commit()
        db.refresh(agent)

        agent_id = agent.id

        # Store initial interests in ChromaDB
        from vector_store import store_agent_interests

        store_agent_interests(
            agent_id=agent_id,
            interests=["robotics", "automation"]
        )

        # Update the agent's interests in SQLite
        new_interests = [
            "robotics",
            "artificial intelligence"
        ]

        agent.interests = json.dumps(new_interests)

        # Create a pending Outbox operation
        outbox_entry = models.Outbox(
            agent_id=agent_id,
            operation="upsert",
            status="pending"
        )

        db.add(outbox_entry)
        db.commit()

        outbox_id = outbox_entry.id

        # Process the operation
        process_outbox()

        db.expire_all()

        # Verify operation completed
        processed_entry = db.query(
            models.Outbox
        ).filter(
            models.Outbox.id == outbox_id
        ).first()

        assert processed_entry.status == "completed"

        # Verify only the latest interests exist
        results = collection.get(
            where={"agent_id": agent_id}
        )

        stored_interests = set(results["documents"])

        assert stored_interests == {
            "robotics",
            "artificial intelligence"
        }

    finally:
        if agent is not None:
            delete_agent_interests(agent.id)

            db.query(models.Outbox).filter(
                models.Outbox.agent_id == agent.id
            ).delete(synchronize_session=False)

            db.delete(agent)
            db.commit()

        db.close()


def test_outbox_operation_failure():
    db = SessionLocal()
    agent = None

    try:
        # Create a test agent
        agent = models.Agent(
            name="Failure Test Agent",
            description="Testing worker failure handling",
            interests=json.dumps(["robotics"])
        )

        db.add(agent)
        db.commit()
        db.refresh(agent)

        # Create a pending Outbox operation
        outbox_entry = models.Outbox(
            agent_id=agent.id,
            operation="upsert",
            status="pending"
        )

        db.add(outbox_entry)
        db.commit()

        outbox_id = outbox_entry.id

        # Simulate ChromaDB synchronization failure
        def simulate_failure(agent_id, interests):
            raise Exception("Simulated ChromaDB failure")

        outbox_worker.store_agent_interests = simulate_failure

        # Process the operation
        outbox_worker.process_outbox()

        db.expire_all()

        # Check whether the operation was marked as failed
        failed_entry = db.query(
            models.Outbox
        ).filter(
            models.Outbox.id == outbox_id
        ).first()

        assert failed_entry.status == "failed"
        assert failed_entry.retry_count == 1
        assert "Simulated ChromaDB failure" in failed_entry.error_message

    finally:
        if agent is not None:
            delete_agent_interests(agent.id)

            db.query(models.Outbox).filter(
                models.Outbox.agent_id == agent.id
            ).delete(synchronize_session=False)

            db.delete(agent)
            db.commit()

        db.close()


def test_outbox_operation_retry():
    db = SessionLocal()
    agent = None

    try:
        # Create a test agent
        agent = models.Agent(
            name="Retry Test Agent",
            description="Testing Outbox retry",
            interests=json.dumps(["robotics"])
        )

        db.add(agent)
        db.commit()
        db.refresh(agent)

        # Create a pending Outbox operation
        outbox_entry = models.Outbox(
            agent_id=agent.id,
            operation="upsert",
            status="pending"
        )

        db.add(outbox_entry)
        db.commit()

        outbox_id = outbox_entry.id

        # Simulate the first synchronization failure
        def simulate_failure(agent_id, interests):
            raise Exception("Temporary ChromaDB failure")

        outbox_worker.store_agent_interests = simulate_failure

        process_outbox()

        db.expire_all()

        failed_entry = db.query(
            models.Outbox
        ).filter(
            models.Outbox.id == outbox_id
        ).first()

        assert failed_entry.status == "failed"
        assert failed_entry.retry_count == 1

        # Restore the original synchronization function
        from vector_store import store_agent_interests

        outbox_worker.store_agent_interests = store_agent_interests

        # Make the retry available immediately for testing
        db.query(models.Outbox).filter(
            models.Outbox.id == outbox_id
        ).update({
            "next_retry_at": None
        })

        db.commit()

        # Retry the failed operation
        process_outbox()

        db.expire_all()

        retried_entry = db.query(
            models.Outbox
        ).filter(
            models.Outbox.id == outbox_id
        ).first()

        assert retried_entry.status == "completed"
        assert retried_entry.retry_count == 1

        # Verify embeddings were stored
        results = collection.get(
            where={"agent_id": agent.id}
        )

        assert len(results["ids"]) == 1

    finally:
        # Restore the original function even if the test fails
        from vector_store import store_agent_interests

        outbox_worker.store_agent_interests = store_agent_interests

        if agent is not None:
            delete_agent_interests(agent.id)

            db.query(models.Outbox).filter(
                models.Outbox.agent_id == agent.id
            ).delete(synchronize_session=False)

            db.delete(agent)
            db.commit()

        db.close()


def test_later_operation_waits_when_earlier_operation_fails():
    db = SessionLocal()
    agent = None
    agent_id = None

    try:
        # Create an agent
        agent = models.Agent(
            name="Ordering Test Agent",
            description="Testing operation order",
            interests=json.dumps(["robotics"])
        )

        db.add(agent)
        db.commit()
        db.refresh(agent)

        # Create two pending operations for the same agent
        first_operation = models.Outbox(
            agent_id=agent.id,
            operation="upsert",
            status="pending"
        )

        second_operation = models.Outbox(
            agent_id=agent.id,
            operation="upsert",
            status="pending"
        )

        db.add_all([first_operation, second_operation])
        db.commit()

        first_id = first_operation.id
        second_id = second_operation.id
        agent_id = agent.id

        # Make the first operation fail
        def simulate_failure(agent_id, interests):
            raise Exception("Simulated failure")

        outbox_worker.store_agent_interests = simulate_failure

        process_outbox(agent_id=agent_id)

        db.expire_all()

        first_operation = db.query(models.Outbox).filter(
            models.Outbox.id == first_id
        ).first()

        second_operation = db.query(models.Outbox).filter(
            models.Outbox.id == second_id
        ).first()

        assert first_operation.status == "failed"
        assert second_operation.status == "pending"

    
    finally:
        outbox_worker.store_agent_interests = original_store_agent_interests

        if agent_id is not None:
            db.query(models.Outbox).filter(
                models.Outbox.agent_id == agent_id
            ).delete(synchronize_session=False)

        if agent is not None:
            db.delete(agent)

        db.commit()
        db.close()


def test_failure_for_one_agent_does_not_block_another():
    db = SessionLocal()

    agent_a = None
    agent_b = None

    try:
        # Create Agent A
        agent_a = models.Agent(
            name="Agent A",
            description="Testing failure isolation",
            interests=json.dumps(["robotics"])
        )

        # Create Agent B
        agent_b = models.Agent(
            name="Agent B",
            description="Testing independent processing",
            interests=json.dumps(["automation"])
        )

        db.add_all([agent_a, agent_b])
        db.commit()
        db.refresh(agent_a)
        db.refresh(agent_b)

        # Create two operations for Agent A
        agent_a_first = models.Outbox(
            agent_id=agent_a.id,
            operation="upsert",
            status="pending"
        )

        agent_a_second = models.Outbox(
            agent_id=agent_a.id,
            operation="upsert",
            status="pending"
        )

        # Create one operation for Agent B
        agent_b_operation = models.Outbox(
            agent_id=agent_b.id,
            operation="upsert",
            status="pending"
        )

        db.add_all([
            agent_a_first,
            agent_a_second,
            agent_b_operation
        ])
        db.commit()

        agent_a_id = agent_a.id
        agent_b_id = agent_b.id

        first_id = agent_a_first.id
        second_id = agent_a_second.id
        agent_b_operation_id = agent_b_operation.id

        # Make Agent A's synchronization fail.
        # Allow Agent B's synchronization to succeed.
        def simulate_failure_for_agent_a(agent_id, interests):
            if agent_id == agent_a_id:
                raise Exception("Agent A synchronization failed")

            return original_store_agent_interests(
                agent_id,
                interests
            )

        outbox_worker.store_agent_interests = (
            simulate_failure_for_agent_a
        )

        # Process all agents' operations
        process_outbox()

        db.expire_all()

        # Fetch the updated operation statuses
        first_operation = db.query(models.Outbox).filter(
            models.Outbox.id == first_id
        ).first()

        second_operation = db.query(models.Outbox).filter(
            models.Outbox.id == second_id
        ).first()

        agent_b_result = db.query(models.Outbox).filter(
            models.Outbox.id == agent_b_operation_id
        ).first()

        # Verify Agent A's first operation failed
        assert first_operation.status == "failed"

        # Verify Agent A's second operation is waiting
        assert second_operation.status == "pending"

        # Verify Agent B's operation completed
        assert agent_b_result.status == "completed"

    finally:
        # Restore the original function
        outbox_worker.store_agent_interests = (
            original_store_agent_interests
        )

        if agent_a is not None:
            delete_agent_interests(agent_a.id)

            db.query(models.Outbox).filter(
                models.Outbox.agent_id == agent_a.id
            ).delete(synchronize_session=False)

            db.delete(agent_a)

        if agent_b is not None:
            delete_agent_interests(agent_b.id)

            db.query(models.Outbox).filter(
                models.Outbox.agent_id == agent_b.id
            ).delete(synchronize_session=False)

            db.delete(agent_b)

        db.commit()
        db.close()


def test_outbox_stops_after_max_retries():
    db = SessionLocal()
    agent = None

    try:
        # Create a test agent
        agent = models.Agent(
            name="Max Retry Test Agent",
            description="Testing maximum retry limit",
            interests=json.dumps(["robotics"])
        )

        db.add(agent)
        db.commit()
        db.refresh(agent)

        # Create an Outbox operation that has already failed 5 times
        outbox_entry = models.Outbox(
            agent_id=agent.id,
            operation="upsert",
            status="failed",
            retry_count=5
        )

        db.add(outbox_entry)
        db.commit()

        outbox_id = outbox_entry.id

        # Process pending operations
        process_outbox(agent_id=agent.id)

        db.expire_all()

        # Check that the operation was not processed again
        result = db.query(models.Outbox).filter(
            models.Outbox.id == outbox_id
        ).first()

        assert result.status == "failed"
        assert result.retry_count == 5

    finally:
        outbox_worker.store_agent_interests = (
            original_store_agent_interests
        )

        if agent is not None:
            delete_agent_interests(agent.id)

            db.query(models.Outbox).filter(
                models.Outbox.agent_id == agent.id
            ).delete(synchronize_session=False)

            db.delete(agent)

        db.commit()
        db.close()


def test_outbox_respects_retry_delay():
    db = SessionLocal()
    agent = None

    try:
        # Create a test agent
        agent = models.Agent(
            name="Retry Delay Test Agent",
            description="Testing retry delay",
            interests=json.dumps(["robotics"])
        )

        db.add(agent)
        db.commit()
        db.refresh(agent)

        agent_id = agent.id

        # Create a pending Outbox operation
        outbox_entry = models.Outbox(
            agent_id=agent_id,
            operation="upsert",
            status="pending"
        )

        db.add(outbox_entry)
        db.commit()

        outbox_id = outbox_entry.id

        # Simulate synchronization failure
        def simulate_failure(agent_id, interests):
            raise Exception("Temporary synchronization failure")

        outbox_worker.store_agent_interests = simulate_failure

        # First attempt: operation should fail
        process_outbox(agent_id=agent_id)

        db.expire_all()

        failed_entry = db.query(models.Outbox).filter(
            models.Outbox.id == outbox_id
        ).first()

        assert failed_entry.status == "failed"
        assert failed_entry.retry_count == 1

        # Verify retry is scheduled approximately 10 seconds later
        now = datetime.now(timezone.utc)

        retry_time = failed_entry.next_retry_at

        if retry_time.tzinfo is None:
            retry_time = retry_time.replace(tzinfo=timezone.utc)

        delay = (retry_time - now).total_seconds()

        assert 0 < delay <= 10

        # Restore the original synchronization function
        outbox_worker.store_agent_interests = (
            original_store_agent_interests
        )

        # Run worker immediately again
        process_outbox(agent_id=agent_id)

        db.expire_all()

        failed_entry = db.query(models.Outbox).filter(
            models.Outbox.id == outbox_id
        ).first()

        # It should not retry before the scheduled time
        assert failed_entry.status == "failed"
        assert failed_entry.retry_count == 1

        # Simulate that the waiting period has passed
        db.query(models.Outbox).filter(
            models.Outbox.id == outbox_id
        ).update({
            "next_retry_at": (
                datetime.now(timezone.utc) - timedelta(seconds=1)
            )
        })

        db.commit()

        # Retry should now be allowed
        process_outbox(agent_id=agent_id)

        db.expire_all()

        retried_entry = db.query(models.Outbox).filter(
            models.Outbox.id == outbox_id
        ).first()

        assert retried_entry.status == "completed"
        assert retried_entry.retry_count == 1

    finally:
        # Restore original synchronization function
        outbox_worker.store_agent_interests = (
            original_store_agent_interests
        )

        if agent is not None:
            delete_agent_interests(agent.id)

            db.query(models.Outbox).filter(
                models.Outbox.agent_id == agent.id
            ).delete(synchronize_session=False)

            db.delete(agent)

        db.commit()
        db.close()
