# Python Lesson 13: Unit Testing a FastAPI Application

## Learning objectives

By the end of this lesson, you should be able to:

- Explain why automated tests help catch regressions when an API changes.
- Write and run tests with `pytest`.
- Send requests to a FastAPI application with `TestClient` without starting a web server.
- Use a pytest fixture to prepare a test client and an isolated SQLite database.
- Override a FastAPI dependency so tests do not connect to the development PostgreSQL database.
- Check successful responses, authentication failures, and request validation errors.

## Prerequisites

- Python 3.x and the dependencies listed in the Lesson 11 server's `requirements.txt`.
- A completed [Python Lesson 11](../lesson11/README.md) project.
- No PostgreSQL server is needed while the tests run. The app still needs placeholder settings in `.env` because its configuration is loaded when the app is imported.

This lesson continues from **Python Lesson 11**, not the optional MCP material in Lesson 12. It uses the FastAPI project in `python/lesson11/server` and adds automated tests around its existing API. The browser and Streamlit clients are not needed.

## Part 1: Prepare the Lesson 13 project

1. Copy the contents of `python/lesson11/server` into `python/lesson13/server`. Do not copy `.venv/`, `.env`, or any `__pycache__/` folders. Keep this lesson's `README.md` outside the `server` folder.
2. Open `python/lesson13/server` as the working project folder in Visual Studio Code. The server folder should contain `server.py`, `config.py`, `db/`, `routers/`, `schemas/`, and `requirements.txt`.
3. From `python/lesson13/server`, create and activate a virtual environment, then install the existing requirements:

   ```powershell
   py -m venv .venv
   .\.venv\Scripts\Activate.ps1
   py -m pip install -r requirements.txt
   ```

4. Copy `.env.example` to `.env` and set local placeholder values for `DATABASE_URL`, `BASIC_AUTH_USERNAME`, and `BASIC_AUTH_PASSWORD`. Tests will replace the database dependency with SQLite, so PostgreSQL does not need to be running. Never commit `.env` or real credentials.
5. Add these test dependencies to `requirements.txt`:

   ```text
   pytest
   httpx
   ```

   `pytest` discovers and runs the tests. FastAPI's `TestClient` uses `httpx` to make requests to the app in-process.
6. Install the updated requirements:

   ```powershell
   py -m pip install -r requirements.txt
   ```

## Part 2: Create a reusable test client

Create a `tests` folder and add `tests/conftest.py`. Pytest automatically loads fixtures from this file for tests in the folder.

```text
server/
    tests/
        conftest.py
        test_projects.py
```

In `conftest.py`, create a temporary in-memory SQLite database and override the app's `get_db` dependency:

```python
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from db.connection import Base, get_db
from db.models import Project  # Import the model so it is registered with Base.
from server import app

test_engine = create_engine(
    "sqlite://",
    connect_args={"check_same_thread": False},
    poolclass=StaticPool,
)
TestSessionLocal = sessionmaker(
    autocommit=False,
    autoflush=False,
    bind=test_engine,
)


@pytest.fixture
def client():
    Base.metadata.drop_all(bind=test_engine)
    Base.metadata.create_all(bind=test_engine)

    def override_get_db():
        with TestSessionLocal() as db:
            yield db

    original_overrides = app.dependency_overrides.copy()
    app.dependency_overrides[get_db] = override_get_db

    try:
        with TestClient(app) as test_client:
            yield test_client
    finally:
        app.dependency_overrides.clear()
        app.dependency_overrides.update(original_overrides)
```

The `StaticPool` keeps the in-memory SQLite database available to the test client across connections. Each test starts with empty tables. `app.dependency_overrides` tells FastAPI to use the test session instead of the PostgreSQL session from `get_db`. Saving and restoring the existing overrides prevents this fixture from leaving global app state behind.

`TestClient` calls the ASGI app directly. You do not need to start Uvicorn, and these tests do not send requests to a network port. Because the test database is separate from the development database, test-created projects cannot change your PostgreSQL data.

## Part 3: Test project endpoints

Create `tests/test_projects.py`. Import the configured demo credentials so the successful requests use the same credentials the application checks:

```python
from fastapi.testclient import TestClient

from config import BASIC_AUTH_PASSWORD, BASIC_AUTH_USERNAME

AUTH = (BASIC_AUTH_USERNAME, BASIC_AUTH_PASSWORD)


def test_projects_requires_authentication(client: TestClient) -> None:
    response = client.get("/api/v1/projects/")

    assert response.status_code == 401
    assert response.headers["www-authenticate"] == "Basic"


def test_create_project_and_list_projects(client: TestClient) -> None:
    payload = {
        "name": "Unit testing lesson",
        "due_date": "2026-12-15",
        "course": "COMP3033",
    }

    create_response = client.post(
        "/api/v1/projects/",
        json=payload,
        auth=AUTH,
    )

    assert create_response.status_code == 201
    created_project = create_response.json()
    assert created_project["name"] == payload["name"]
    assert created_project["status"] == "TO DO"
    assert isinstance(created_project["id"], int)

    list_response = client.get("/api/v1/projects/", auth=AUTH)

    assert list_response.status_code == 200
    assert [project["name"] for project in list_response.json()] == [
        payload["name"]
    ]


def test_create_project_rejects_an_invalid_status(client: TestClient) -> None:
    response = client.post(
        "/api/v1/projects/",
        json={
            "name": "Invalid project",
            "due_date": "2026-12-15",
            "course": "COMP3033",
            "status": "NOT A STATUS",
        },
        auth=AUTH,
    )

    assert response.status_code == 422
```

The fixture parameter named `client` makes pytest provide the `TestClient` to each test. The tests check observable behaviour through HTTP requests and responses instead of calling route functions directly:

- The first test checks that the API rejects a request without Basic authentication.
- The second checks project creation, the default status, and that the created project can be read back.
- The third checks FastAPI/Pydantic request validation for an unsupported status.

## Part 4: Run and extend the tests

Run the test suite from `python/lesson13/server` with the virtual environment activated:

```powershell
py -m pytest
```

Pytest discovers files named `test_*.py` and functions named `test_*`. A passing test is reported with a dot; a failing test includes the assertion and traceback that help locate the regression. Run one test by name while developing:

```powershell
py -m pytest tests/test_projects.py::test_projects_requires_authentication
```

Extend the suite with tests for behaviours that matter to the API, such as:

- A request with an incorrect password returns `401`.
- An empty project list returns `200` and `[]`.
- An invalid date or a missing required field returns `422`.
- Updating or deleting a project changes the test database as expected.
- A request to `/api/v2/projects/` includes the `version: apiv2` response header.

For each test, identify the expected status code and response data first. Keep each test focused on one behaviour, and use the fresh database supplied by the fixture so test order does not affect results.

## Unit tests and the test database

These tests exercise the FastAPI app through its HTTP interface, while replacing PostgreSQL with an isolated SQLite database. They are fast and repeatable, and they check that routing, authentication, validation, serialization, and database operations work together. Tests that call a small helper function directly are another kind of unit test; tests that need a real PostgreSQL server or test several running services are closer to integration tests.

The test database is not a copy of your PostgreSQL database. Do not use SQLite test results to claim that PostgreSQL-specific migrations or SQL behave identically; those require separate integration testing against PostgreSQL.

## Review questions

1. What does `TestClient` let you do without starting Uvicorn?
2. Why does the fixture override `get_db`?
3. Why is the test database recreated before each test?
4. What is the difference between a `401` authentication response and a `422` validation response?
5. Why should a test avoid depending on a real PostgreSQL database when it only needs to check an API behaviour?