from vector_store import (
    collection,
    store_agent_interests,
    search_similar_interests,
    delete_agent_interests
)

from embeddings import generate_embedding


def test_store_agent_interests():
    agent_id = 999

    store_agent_interests(
        agent_id,
        ["artificial intelligence", "machine learning"]
    )

    results = collection.get(
        where={"agent_id": agent_id}
    )

    assert len(results["ids"]) == 2

    delete_agent_interests(agent_id)


def test_search_similar_interests():
    agent_id = 998

    store_agent_interests(
        agent_id,
        ["artificial intelligence"]
    )

    post_embedding = generate_embedding(
        "Machine learning and AI technologies"
    )

    results = search_similar_interests(
        post_embedding,
        limit=10
    )

    assert results["ids"]
    assert f"agent_{agent_id}_interest_0" in results["ids"][0]

    delete_agent_interests(agent_id)


def test_delete_agent_interests():
    agent_id = 997

    store_agent_interests(
        agent_id,
        ["robotics", "automation"]
    )

    delete_agent_interests(agent_id)

    results = collection.get(
        where={"agent_id": agent_id}
    )

    assert len(results["ids"]) == 0
