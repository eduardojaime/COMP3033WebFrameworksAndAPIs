# Main FastMCP server file for the project
from datetime import date
from typing import Annotated, Literal

from sqlalchemy.orm import Session

from fastmcp import FastMCP
from mcp.types import ToolAnnotations
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select

from db.connection import SessionLocal
from db.models import Project

# Define allowed project status (from schemas in FastAPI project)
ProjectStatus = Literal["TO DO", "IN PROGRESS", "DONE"]

# Every tool is read only, tell clients this fact by setting the tool_annotations to ToolAnnotations.READ_ONLY
READ_ONLY = ToolAnnotations(readOnlyHint=True, openWorldHint=False)

# Configure mcp server
mcp = FastMCP(
    name="Project Tracker Tools",
    instructions="Read-only tools to access projects stored in PostgreSQL database.",
    mask_error_details=True,
)

# Declare ProjectSummary class
class ProjectSummary(BaseModel):
    """Pydantic model for project summary information."""
    model_config = ConfigDict(from_attributes=True)
    id: int
    name: str
    due_date: date
    status: ProjectStatus

# Declare tools
# Return list of all projects in the db (limit 100 for now)
@mcp.tool(annotations=READ_ONLY)
def list_projects(
    pageNumber: int = 1, # limit or page size will be set programmatically
    status: ProjectStatus | None = None, # optional filter by status, if not provided, all projects will be returned
    ) -> list[ProjectSummary]:

    # Pagination logic > calculate offset based on page number and hardcoded limit
    limit = 100
    offset = (pageNumber - 1) * limit # e.g. page 1 = offset 0, page 2 = offset 10, page 3 = offset 20, etc.

    # Create a new database session
    with SessionLocal() as db:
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
    
# Code to run the server
if __name__ == "__main__":
    # run as stdio transport
    mcp.run()