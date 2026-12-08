from datetime import date
from typing import Annotated, Literal

from fastmcp import FastMCP
from fastmcp.exceptions import ToolError
from mcp.types import ToolAnnotations
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select

from db.connection import SessionLocal
from db.models import Project

ProjectStatus = Literal["TO DO", "IN PROGRESS", "DONE"]

# every tool here only reads data, so tell clients that
READ_ONLY = ToolAnnotations(readOnlyHint=True, openWorldHint=False)

mcp = FastMCP(
    name="Project Tracker",
    instructions=(
        "Read-only access to course projects stored in PostgreSQL. "
        "Call list_courses first if you are unsure which course names exist."
    ),
    # unexpected errors (such as a database failure) are hidden from the model;
    # messages from ToolError are still shown
    mask_error_details=True,
)


class ProjectSummary(BaseModel):
    """The fields of a project that a model needs."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    course: str
    status: ProjectStatus
    due_date: date


@mcp.tool(annotations=READ_ONLY)
def list_courses() -> list[str]:
    """List the distinct course names that have projects, in alphabetical order."""
    with SessionLocal() as db:
        return list(db.scalars(select(Project.course).distinct().order_by(Project.course)))


@mcp.tool(annotations=READ_ONLY)
def list_projects(
    course: Annotated[str | None, Field(description="Exact course name, e.g. 'WebAPIs'. Use list_courses to see valid values.")] = None,
    status: Annotated[ProjectStatus | None, Field(description="Only projects with this status")] = None,
    name_contains: Annotated[str | None, Field(description="Case-insensitive text that must appear in the project name")] = None,
    due_after: Annotated[date | None, Field(description="Only projects due on or after this date (YYYY-MM-DD)")] = None,
    due_before: Annotated[date | None, Field(description="Only projects due on or before this date (YYYY-MM-DD)")] = None,
    limit: Annotated[int, Field(ge=1, le=50, description="Maximum number of projects to return")] = 10,
) -> list[ProjectSummary]:
    """Find projects, soonest due date first. All filters are optional and are combined with AND."""
    stmt = select(Project)

    if course is not None:
        stmt = stmt.where(Project.course == course)
    if status is not None:
        stmt = stmt.where(Project.status == status)
    if name_contains:
        # autoescape treats % and _ in the text as ordinary characters
        stmt = stmt.where(Project.name.icontains(name_contains, autoescape=True))
    if due_after is not None:
        stmt = stmt.where(Project.due_date >= due_after)
    if due_before is not None:
        stmt = stmt.where(Project.due_date <= due_before)

    # id is a tie-breaker so results are stable when due dates match
    stmt = stmt.order_by(Project.due_date.asc(), Project.id.asc()).limit(limit)

    with SessionLocal() as db:
        return [ProjectSummary.model_validate(row) for row in db.scalars(stmt)]


@mcp.tool(annotations=READ_ONLY)
def get_project(project_id: Annotated[int, Field(description="The project's numeric ID")]) -> ProjectSummary:
    """Get a single project by its ID."""
    with SessionLocal() as db:
        project = db.get(Project, project_id)
        if project is None:
            # ToolError messages reach the model, so make them actionable
            raise ToolError(f"No project with id {project_id}. Use list_projects to find valid IDs.")
        return ProjectSummary.model_validate(project)


@mcp.tool(annotations=READ_ONLY)
def count_projects_by_status(
    course: Annotated[str | None, Field(description="Limit the counts to this course")] = None,
) -> dict[str, int]:
    """Count projects for each status. Statuses with no projects are reported as 0."""
    stmt = select(Project.status, func.count()).group_by(Project.status)
    if course is not None:
        stmt = stmt.where(Project.course == course)

    counts = {"TO DO": 0, "IN PROGRESS": 0, "DONE": 0}
    with SessionLocal() as db:
        for status, total in db.execute(stmt):
            counts[status] = total
    return counts


if __name__ == "__main__":
    mcp.run()
