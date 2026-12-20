import json

from database import SessionLocal
import models
from vector_store import store_agent_interests


db = SessionLocal()

try:
    agents = db.query(models.Agent).all()

    for agent in agents:
        interests = json.loads(agent.interests or "[]")

        if interests:
            store_agent_interests(
                agent_id=agent.id,
                interests=interests
            )
            print(f"Synced agent {agent.id}: {agent.name}")

    print("Agent synchronization completed.")

finally:
    db.close()
