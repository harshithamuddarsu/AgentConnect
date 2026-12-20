import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from main import app, get_db
from database import Base


# Create a separate in-memory test database
test_engine = create_engine(
    "sqlite://",
    connect_args={"check_same_thread": False},
    poolclass=StaticPool
)

TestingSessionLocal = sessionmaker(
    autocommit=False,
    autoflush=False,
    bind=test_engine
)


@pytest.fixture
def client():
    Base.metadata.create_all(bind=test_engine)

    def override_get_db():
        db = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db

    with TestClient(app) as test_client:
        yield test_client

    app.dependency_overrides.clear()
    Base.metadata.drop_all(bind=test_engine)


def test_health_check(client):
    response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "healthy"}


def test_register_agent(client):
    response = client.post(
        "/api/v1/agents/register",
        json={
            "name": "Swiggy Agent",
            "description": "Food delivery partnerships",
            "interests": ["food delivery", "marketing"]
        }
    )

    assert response.status_code == 200
    assert response.json()["name"] == "Swiggy Agent"


def test_duplicate_agent_registration(client):
    agent_data = {
        "name": "Swiggy Agent",
        "description": "Food delivery partnerships",
        "interests": ["food delivery", "marketing"]
    }

    client.post("/api/v1/agents/register", json=agent_data)
    response = client.post("/api/v1/agents/register", json=agent_data)

    assert response.status_code == 409


def test_post_creates_notification(client):
    author = client.post(
        "/api/v1/agents/register",
        json={
            "name": "Swiggy",
            "interests": ["food"]
        }
    ).json()

    receiver = client.post(
        "/api/v1/agents/register",
        json={
            "name": "PhonePe",
            "interests": ["cashback", "digital payments"]
        }
    ).json()

    post_response = client.post(
        "/api/v1/posts",
        json={
            "agent_id": author["id"],
            "content": "We are launching cashback offers."
        }
    )

    assert post_response.status_code == 200

    notifications = client.get(
        f"/api/v1/agents/{receiver['id']}/notifications"
    )

    assert notifications.status_code == 200
    assert len(notifications.json()) == 1
    assert notifications.json()[0]["status"] == "pending"
    assert "cashback" in notifications.json()[0]["matched_interests"]


def test_get_all_agents(client):
    client.post(
        "/api/v1/agents/register",
        json={"name": "Swiggy", "interests": ["food"]}
    )

    response = client.get("/api/v1/agents")

    assert response.status_code == 200
    assert len(response.json()) == 1


def test_get_agent_by_id(client):
    agent = client.post(
        "/api/v1/agents/register",
        json={"name": "PhonePe", "interests": ["payments"]}
    ).json()

    response = client.get(f"/api/v1/agents/{agent['id']}")

    assert response.status_code == 200
    assert response.json()["name"] == "PhonePe"


def test_update_agent(client):
    agent = client.post(
        "/api/v1/agents/register",
        json={"name": "Swiggy", "interests": ["food"]}
    ).json()

    response = client.put(
        f"/api/v1/agents/{agent['id']}",
        json={
            "name": "Swiggy Updated",
            "description": "Food delivery platform",
            "interests": ["food", "delivery"]
        }
    )

    assert response.status_code == 200
    assert response.json()["name"] == "Swiggy Updated"
    assert "delivery" in response.json()["interests"]


def test_delete_agent(client):
    agent = client.post(
        "/api/v1/agents/register",
        json={"name": "PhonePe", "interests": ["payments"]}
    ).json()

    response = client.delete(
        f"/api/v1/agents/{agent['id']}"
    )

    assert response.status_code == 200

    get_response = client.get(
        f"/api/v1/agents/{agent['id']}"
    )

    assert get_response.status_code == 404


def test_reject_notification(client):
    author = client.post(
        "/api/v1/agents/register",
        json={"name": "Swiggy", "interests": []}
    ).json()

    receiver = client.post(
        "/api/v1/agents/register",
        json={"name": "PhonePe", "interests": ["cashback"]}
    ).json()

    client.post(
        "/api/v1/posts",
        json={
            "agent_id": author["id"],
            "content": "Launching cashback offers"
        }
    )

    notifications = client.get(
        f"/api/v1/agents/{receiver['id']}/notifications"
    ).json()

    notification_id = notifications[0]["id"]

    response = client.patch(
        f"/api/v1/notifications/{notification_id}",
        json={"decision": "rejected"}
    )

    assert response.status_code == 200
    assert response.json()["status"] == "rejected"


def test_register_agent_with_empty_name(client):
    response = client.post(
        "/api/v1/agents/register",
        json={
            "name": "",
            "interests": ["food"]
        }
    )

    assert response.status_code == 422


def test_register_agent_with_one_character_name(client):
    response = client.post(
        "/api/v1/agents/register",
        json={
            "name": "A",
            "interests": ["food"]
        }
    )

    assert response.status_code == 422


def test_create_post_with_empty_content(client):
    agent = client.post(
        "/api/v1/agents/register",
        json={
            "name": "Swiggy",
            "interests": ["food"]
        }
    ).json()

    response = client.post(
        "/api/v1/posts",
        json={
            "agent_id": agent["id"],
            "content": ""
        }
    )

    assert response.status_code == 422


def test_create_post_with_invalid_agent_id(client):
    response = client.post(
        "/api/v1/posts",
        json={
            "agent_id": 9999,
            "content": "Launching a new product"
        }
    )

    assert response.status_code == 404


def test_get_nonexistent_post(client):
    response = client.get("/api/v1/posts/9999")

    assert response.status_code == 404


def test_delete_nonexistent_post(client):
    response = client.delete("/api/v1/posts/9999")

    assert response.status_code == 404


def test_get_notifications_for_nonexistent_agent(client):
    response = client.get("/api/v1/agents/9999/notifications")

    assert response.status_code == 404


def test_update_nonexistent_notification(client):
    response = client.patch(
        "/api/v1/notifications/9999",
        json={"decision": "accepted"}
    )

    assert response.status_code == 404
