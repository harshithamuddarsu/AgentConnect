import ollama
import numpy as np

sentences = [
    "Artificial intelligence and machine learning",
    "AI and machine learning technologies",
    "I love eating pizza"
]

response = ollama.embed(
    model="nomic-embed-text",
    input=sentences
)

embeddings = response["embeddings"]

# Calculate cosine similarity
def cosine_similarity(a, b):
    a = np.array(a)
    b = np.array(b)

    return np.dot(a, b) / (
        np.linalg.norm(a) * np.linalg.norm(b)
    )


similarity_1 = cosine_similarity(
    embeddings[0], embeddings[1]
)

similarity_2 = cosine_similarity(
    embeddings[0], embeddings[2]
)

print("AI vs AI-related sentence:", round(similarity_1, 4))
print("AI vs Pizza sentence:", round(similarity_2, 4))
