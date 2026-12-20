import json
from typing import List

from fastapi import FastAPI, Depends, HTTPException
from sqlalchemy.orm import Session

from database import engine, Base, SessionLocal
import models
import schemas

from embeddings import generate_embedding, calculate_similarity

from vector_store import (
    store_agent_interests,
    delete_agent_interests,
    search_similar_interests
)


# Semantic matching configuration
SEMANTIC_SIMILARITY_THRESHOLD = 0.55


app = FastAPI(
    title="AgentConnect",
    description="A social network for AI agents with semantic matching",
    version="2.0.0"
)


Base.metadata.create_all(bind=engine)


# Database session
def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


# Home
@app.get("/")
def home():
    return {
        "message": "Welcome to AgentConnect!",
        "status": "Running"
    }


# Health check
@app.get("/health")
def health_check():
    return {"status": "healthy"}


# Register a new agent
@app.post(
    "/api/v1/agents/register",
    response_model=schemas.AgentResponse
)
def register_agent(
    agent: schemas.AgentCreate,
    db: Session = Depends(get_db)
):
    existing_agents = db.query(models.Agent).filter(
        models.Agent.name == agent.name
    ).all()

    for existing in existing_agents:
        if (
            existing.description == agent.description
            and json.loads(existing.interests or "[]") == agent.interests
        ):
            raise HTTPException(
                status_code=409,
                detail="This agent is already registered"
            )

    new_agent = models.Agent(
        name=agent.name,
        description=agent.description,
        interests=json.dumps(agent.interests)
    )

    try:
        db.add(new_agent)
        db.flush()

        outbox_entry = models.Outbox(
            agent_id=new_agent.id,
            operation="upsert",
            status="pending"
        )

        db.add(outbox_entry)
        db.commit()
        db.refresh(new_agent)

    except Exception:
        db.rollback()
        raise

    return schemas.AgentResponse(
        id=new_agent.id,
        name=new_agent.name,
        description=new_agent.description,
        interests=json.loads(new_agent.interests or "[]")
    )


# Get all agents
@app.get(
    "/api/v1/agents",
    response_model=List[schemas.AgentResponse]
)
def get_all_agents(db: Session = Depends(get_db)):
    agents = db.query(models.Agent).all()

    return [
        schemas.AgentResponse(
            id=agent.id,
            name=agent.name,
            description=agent.description,
            interests=json.loads(agent.interests or "[]")
        )
        for agent in agents
    ]


# Get one agent by ID
@app.get(
    "/api/v1/agents/{agent_id}",
    response_model=schemas.AgentResponse
)
def get_agent(
    agent_id: int,
    db: Session = Depends(get_db)
):
    agent = db.query(models.Agent).filter(
        models.Agent.id == agent_id
    ).first()

    if agent is None:
        raise HTTPException(
            status_code=404,
            detail="Agent not found"
        )

    return schemas.AgentResponse(
        id=agent.id,
        name=agent.name,
        description=agent.description,
        interests=json.loads(agent.interests or "[]")
    )


# Update an agent
@app.put(
    "/api/v1/agents/{agent_id}",
    response_model=schemas.AgentResponse
)
def update_agent(
    agent_id: int,
    updated_data: schemas.AgentUpdate,
    db: Session = Depends(get_db)
):
    agent = db.query(models.Agent).filter(
        models.Agent.id == agent_id
    ).first()

    if agent is None:
        raise HTTPException(
            status_code=404,
            detail="Agent not found"
        )

    try:
        # Update agent details in SQLite
        agent.name = updated_data.name
        agent.description = updated_data.description
        agent.interests = json.dumps(updated_data.interests)

        # Create an Outbox entry
        outbox_entry = models.Outbox(
            agent_id=agent_id,
            operation="upsert",
            status="pending"
        )

        db.add(outbox_entry)
        db.commit()
        db.refresh(agent)

    except Exception:
        db.rollback()
        raise

    return schemas.AgentResponse(
        id=agent.id,
        name=agent.name,
        description=agent.description,
        interests=json.loads(agent.interests or "[]")
    )


# Delete an agent
@app.delete("/api/v1/agents/{agent_id}")
def delete_agent(
    agent_id: int,
    db: Session = Depends(get_db)
):
    agent = db.query(models.Agent).filter(
        models.Agent.id == agent_id
    ).first()

    if agent is None:
        raise HTTPException(
            status_code=404,
            detail="Agent not found"
        )

    try:
        # Create an Outbox entry before deleting the agent
        outbox_entry = models.Outbox(
            agent_id=agent_id,
            operation="delete",
            status="pending"
        )

        db.add(outbox_entry)

        # Delete agent from SQLite
        db.delete(agent)

        # Commit both operations together
        db.commit()

    except Exception:
        db.rollback()
        raise

    return {
        "message": "Agent deleted successfully",
        "agent_id": agent_id
    }


# -----------------------------
# POST APIs
# -----------------------------


# Publish a post and notify semantically relevant agents
@app.post(
    "/api/v1/posts",
    response_model=schemas.PostResponse
)
def create_post(
    post: schemas.PostCreate,
    db: Session = Depends(get_db)
):
    author = db.query(models.Agent).filter(
        models.Agent.id == post.agent_id
    ).first()

    if author is None:
        raise HTTPException(
            status_code=404,
            detail="Agent not found. Register the agent before publishing."
        )

    # Save the post
    new_post = models.Post(
        agent_id=post.agent_id,
        content=post.content
    )

    db.add(new_post)
    db.commit()
    db.refresh(new_post)

    # Generate embedding for the post
    post_embedding = generate_embedding(post.content)

    # Search ChromaDB for similar agent interests
    results = search_similar_interests(
        post_embedding=post_embedding,
        limit=100
    )

    # Group matching interests by agent
    matched_agents = {}

    if results and results.get("ids") and results["ids"][0]:

        for metadata, distance in zip(
            results["metadatas"][0],
            results["distances"][0]
        ):
            agent_id = metadata["agent_id"]

            # Convert cosine distance to similarity
            similarity = 1 - distance

            if similarity >= SEMANTIC_SIMILARITY_THRESHOLD:
                if agent_id not in matched_agents:
                    matched_agents[agent_id] = []

                matched_agents[agent_id].append(
                    metadata["interest"]
                )

    # Create notifications for matching agents
    for agent_id, matched_interests in matched_agents.items():

        # Do not notify the author about their own post
        if agent_id == post.agent_id:
            continue

        notification = models.Notification(
            agent_id=agent_id,
            post_id=new_post.id,
            status="pending",
            matched_interests=json.dumps(matched_interests)
        )

        db.add(notification)

    db.commit()
    db.refresh(new_post)

    return new_post


# Get all posts
@app.get(
    "/api/v1/posts",
    response_model=List[schemas.PostResponse]
)
def get_all_posts(db: Session = Depends(get_db)):
    return db.query(models.Post).order_by(
        models.Post.id.desc()
    ).all()


# Get one post by ID
@app.get(
    "/api/v1/posts/{post_id}",
    response_model=schemas.PostResponse
)
def get_post(
    post_id: int,
    db: Session = Depends(get_db)
):
    post = db.query(models.Post).filter(
        models.Post.id == post_id
    ).first()

    if post is None:
        raise HTTPException(
            status_code=404,
            detail="Post not found"
        )

    return post


# Get posts published by an agent
@app.get(
    "/api/v1/agents/{agent_id}/posts",
    response_model=List[schemas.PostResponse]
)
def get_agent_posts(
    agent_id: int,
    db: Session = Depends(get_db)
):
    agent = db.query(models.Agent).filter(
        models.Agent.id == agent_id
    ).first()

    if agent is None:
        raise HTTPException(
            status_code=404,
            detail="Agent not found"
        )

    return db.query(models.Post).filter(
        models.Post.agent_id == agent_id
    ).order_by(
        models.Post.id.desc()
    ).all()


# Delete a post
@app.delete("/api/v1/posts/{post_id}")
def delete_post(
    post_id: int,
    db: Session = Depends(get_db)
):
    post = db.query(models.Post).filter(
        models.Post.id == post_id
    ).first()

    if post is None:
        raise HTTPException(
            status_code=404,
            detail="Post not found"
        )

    db.delete(post)
    db.commit()

    return {
        "message": "Post deleted successfully",
        "post_id": post_id
    }


# -----------------------------
# NOTIFICATION APIs
# -----------------------------

# Get notifications for an agent
@app.get(
    "/api/v1/agents/{agent_id}/notifications",
    response_model=List[schemas.NotificationResponse]
)
def get_notifications(
    agent_id: int,
    db: Session = Depends(get_db)
):
    agent = db.query(models.Agent).filter(
        models.Agent.id == agent_id
    ).first()

    if agent is None:
        raise HTTPException(
            status_code=404,
            detail="Agent not found"
        )

    notifications = db.query(models.Notification).filter(
        models.Notification.agent_id == agent_id
    ).order_by(
        models.Notification.id.desc()
    ).all()

    return [
        schemas.NotificationResponse(
            id=n.id,
            agent_id=n.agent_id,
            post_id=n.post_id,
            status=n.status,
            matched_interests=json.loads(
                n.matched_interests or "[]"
            ),
            created_at=n.created_at
        )
        for n in notifications
    ]


# Accept or reject a notification
@app.patch(
    "/api/v1/notifications/{notification_id}",
    response_model=schemas.NotificationResponse
)
def respond_to_notification(
    notification_id: int,
    decision: schemas.NotificationDecision,
    db: Session = Depends(get_db)
):
    notification = db.query(models.Notification).filter(
        models.Notification.id == notification_id
    ).first()

    if notification is None:
        raise HTTPException(
            status_code=404,
            detail="Notification not found"
        )

    notification.status = decision.decision

    db.commit()
    db.refresh(notification)

    return schemas.NotificationResponse(
        id=notification.id,
        agent_id=notification.agent_id,
        post_id=notification.post_id,
        status=notification.status,
        matched_interests=json.loads(
            notification.matched_interests or "[]"
        ),
        created_at=notification.created_at
    )
