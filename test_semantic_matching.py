from embeddings import generate_embedding, calculate_similarity

post = "Machine learning is transforming the technology industry."
interest = "artificial intelligence"

post_embedding = generate_embedding(post)
interest_embedding = generate_embedding(interest)

similarity = calculate_similarity(
    post_embedding,
    interest_embedding
)

print("Post:", post)
print("Agent interest:", interest)
print("Similarity score:", round(similarity, 4))
print("Current threshold: 0.65")

if similarity >= 0.65:
    print("Result: MATCH")
else:
    print("Result: NO MATCH")
