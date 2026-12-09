# Import libraries
# WebAPI related
from email.policy import HTTP

from fastapi import FastAPI, Depends, HTTPException, Response, status, Query
# Database related
from sqlalchemy.orm import Session # to manage db connections and sessions
# db modules
from db.connection import get_db # to be able to pass a db connection to the route functions
from db.models import Project
# Pydantic schemas 
from schemas import ProjectRead, ProjectCreate, ProjectUpdate, ProjectStatus
# Basic Auth related
from typing import Annotated, Literal
from fastapi.security import HTTPBasic, HTTPBasicCredentials
# Additional library to help with comparisons
from secrets import compare_digest
# Credentials to compare, CORS policy origins, and other configuration values
from config import BASIC_AUTH_USERNAME, BASIC_AUTH_PASSWORD, CORS_ORIGINS
# CORS middleware to allow cross-origin requests from the frontend
from fastapi.middleware.cors import CORSMiddleware

# Initialize the Security Scheme
basic_auth = HTTPBasic()

# Declare the app object
app = FastAPI(title="Project Tracker API", version="1.0.0", description="A simple API for managing school projects.")

# Configure CORS middleware to allow cross-origin requests from the frontend
app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ORIGINS, # allow only the origins specified in the .env file
    # allow_origins=["*"], # allow all origins (not recommended for production, recommended for public APIs)
    allow_methods=["*"], # allow all methods (GET, POST, PUT, DELETE, etc.)
    allow_headers=["Authorization", "Content-Type"],
    # allow browser to read custom headers like version
    expose_headers=["version"],
    # allow_credentials=True, # allow cookies to be sent with requests
)

# Authentication Middleware
def require_basic_auth(
        credentials: Annotated[HTTPBasicCredentials, Depends(basic_auth)]
) -> str:
    # this function extracts the credentials from the request header (using Annotated)
    # then compares them against the configured values in .env
    # this logic simulates checking from a DB
    username_matches = compare_digest(
        credentials.username,
        BASIC_AUTH_USERNAME
    )
    password_matches = compare_digest(
        credentials.password,
        BASIC_AUTH_PASSWORD
    )
    # If either the username or password doesn't match, raise a 401 Unauthorized error
    if not (username_matches and password_matches):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid credentials",
            headers={"WWW-Authenticate": "Basic"}, # this is required to prompt the user for credentials in the browser
        )
    # otherwise return the username and let the request pass through normally (no more processing here)
    return credentials.username

# Different versions of get_projects method
# Simulates two different modules that have different logic implemented
def get_projects_v1(
    pageNumber: int = Query(default=1, ge=1), # limit or page size will be set programmatically
    status: ProjectStatus | None = None, # optional filter by status, if not provided, all projects will be returned
    db: Session = Depends(get_db)
    ) -> list[Project]:
    # Pagination logic > calculate offset based on page number and hardcoded limit
    limit = 100
    offset = (pageNumber - 1) * limit # e.g. page 1 = offset 0, page 2 = offset 10, page 3 = offset 20, etc.

    # construct query object so we can filter if needed
    query = db.query(Project)

    # condition to filter by status if provided (makes it optional)
    if status is not None:
        query = query.filter(Project.status == status)

    # Query the database for projects with limit and offset
    return (
        query
        .order_by(Project.name.asc())
        .offset(offset)
        .limit(limit)
        .all()
    )

def get_projects_v2() -> list[Project]:
    # This is a placeholder for a different implementation of the get_projects method
    raise HTTPException(
        status_code=status.HTTP_501_NOT_IMPLEMENTED,
        detail="This version of the get_projects method is not implemented yet."
    )

# Define route handlers (endpoints) for the API
# GET endpoint to retrieve all projects from the database
# GET /api/projects
@app.get("/api/projects", 
         response_model=list[ProjectRead], 
         description="Retrieves all projects from the database.",
         tags=["Projects"],
         dependencies=[Depends(require_basic_auth)])
# Dependency injection to get a database session for the request
# The db parameter is automatically provided by FastAPI using the get_db function defined in db/connection.py
# Pagination works by providing pageNumber and limit as query parameters
# e.g.  /api/projects?pageNumber=1&limit=10 will return the first 10 projects
#       /api/projects?pageNumber=2&limit=10 will return the next 10 projects, and so on
def list_projects(
    pageNumber: int = Query(default=1, ge=1), # limit or page size will be set programmatically
    status: ProjectStatus | None = None, # optional filter by status, if not provided, all projects will be returned
    v: Literal["1", "2"] = Query(default="1", description="Version of the API to use. Default is 1."),
    db: Session = Depends(get_db)):
    # Use the appropriate version of the get_projects method based on the v query parameter
    if v == "1":
        return get_projects_v1(pageNumber=pageNumber, status=status, db=db)
    elif v == "2":
        return get_projects_v2()
    else:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Invalid version '{v}' specified. Supported versions are '1' and '2'."
        )

# POST /api/projects
@app.post("/api/projects", 
          response_model=ProjectRead, 
          description="Creates a new project in the database.",
          tags=["Projects"],
          dependencies=[Depends(require_basic_auth)],
          status_code=status.HTTP_201_CREATED) # 201 means created successfully with no response body expected
def create_project(payload: ProjectCreate, db: Session = Depends(get_db)) -> Project:
    new_project = Project(**payload.model_dump()) # unpack the payload into the Project model
    db.add(new_project) # adds to the db session but does not commit, not yet persisted in the actual db
    db.commit() # commit the changes to the database, now the new project is persisted in the db
    db.refresh(new_project) # refreshes the object with data from the db (autogenerated fields like id, created_at, updated_at)
    return new_project

# PUT /api/projects/{project_id} > request body contains the updated data in JSON
@app.put("/api/projects/{project_id}",
         response_model=ProjectRead, 
         description="Updates an existing project in the database.",
         tags=["Projects"],
         dependencies=[Depends(require_basic_auth)],
         status_code=status.HTTP_200_OK)
def update_project(project_id: int, payload: ProjectUpdate, db: Session = Depends(get_db)) -> Project:
    # Find the project by id, if not found, raise a 404 error
    project = db.get(Project, project_id)
    if project is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Project with id {project_id} not found")

    # Update the project with the new data
    # PUT is full update so all updatable fields must be provided in the request body even if there is no change to them
    # Pydantic will take care of the validation of the data types and constraints, so we can safely assign the values 
    project.name = payload.name
    project.due_date = payload.due_date
    project.status = payload.status
    project.description = payload.description

    # Commit the changes to the database and return the updated project
    db.commit()
    db.refresh(project)
    # returns the refreshed/updated project object
    return project

# DELETE /api/projects/{project_id}
@app.delete("/api/projects/{project_id}", 
            description="Deletes an existing project from the database.",
            tags=["Projects"],
            dependencies=[Depends(require_basic_auth)],
            status_code=status.HTTP_204_NO_CONTENT) 
def delete_project(project_id: int, db: Session = Depends(get_db)) -> Response:
    # Find the project by id, if not found, raise a 404 error
    project = db.get(Project, project_id)
    if project is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Project with id {project_id} not found")

    # Delete the project from the database
    db.delete(project)
    # Commit the changes to the database and return a 204 No Content response
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
