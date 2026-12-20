import chromadb

from embeddings import generate_embedding


# Create persistent ChromaDB storage
client = chromadb.PersistentClient(
    path="./chroma_db"
)

# Create or retrieve a collection using cosine distance
collection = client.get_or_create_collection(
    name="agent_interests",
    metadata={"hnsw:space": "cosine"}
)


def store_agent_interests(agent_id: int, interests: list[str]):
    """Generate and store embeddings for an agent's interests."""

    for index, interest in enumerate(interests):

        interest = interest.strip()

        if not interest:
            continue

        embedding = generate_embedding(interest)

        collection.upsert(
            ids=[f"agent_{agent_id}_interest_{index}"],
            embeddings=[embedding],
            documents=[interest],
            metadatas=[{
                "agent_id": agent_id,
                "interest": interest
            }]
        )


def search_similar_interests(
    post_embedding: list[float],
    limit: int = 100
):
    """Find agent interests semantically similar to a post."""

    if collection.count() == 0:
        return []

    results = collection.query(
        query_embeddings=[post_embedding],
        n_results=min(limit, collection.count()),
        include=["metadatas", "documents", "distances"]
    )

    return results


def delete_agent_interests(agent_id: int):
    """Delete all stored interest embeddings for an agent."""

    results = collection.get(
        where={"agent_id": agent_id}
    )

    if results["ids"]:
        collection.delete(ids=results["ids"])
