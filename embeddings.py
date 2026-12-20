import ollama
import numpy as np


EMBEDDING_MODEL = "nomic-embed-text"


def generate_embedding(text: str) -> list[float]:
    """Convert text into a numerical embedding."""

    response = ollama.embed(
        model=EMBEDDING_MODEL,
        input=text
    )

    return response["embeddings"][0]


def calculate_similarity(
    embedding1: list[float],
    embedding2: list[float]
) -> float:
    """Calculate cosine similarity between two embeddings."""

    vector1 = np.array(embedding1)
    vector2 = np.array(embedding2)

    similarity = np.dot(vector1, vector2) / (
        np.linalg.norm(vector1) * np.linalg.norm(vector2)
    )

    return float(similarity)
