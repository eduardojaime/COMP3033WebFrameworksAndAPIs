# Python Lesson 12 (Bonus): Building an MCP Server with FastMCP

## Learning objectives

By the end of this lesson, you should be able to:

- Explain what the Model Context Protocol (MCP) is, and the roles of the host, client, and server.
- Describe MCP's three server primitives (tools, resources, and prompts) and its two transports (stdio and Streamable HTTP).
- Build a simple MCP server with [FastMCP](https://gofastmcp.com) and run it.
- Test a server without an AI model by using the FastMCP client and the MCP Inspector.
- Connect an MCP server to the PostgreSQL `projects` table and expose safe, read-only tools that filter projects.
- Write tool descriptions and parameter types that help a model choose and call tools correctly.
- Register the server with GitHub Copilot in Visual Studio Code and verify that Copilot calls your tools.
- Explain the security risks of giving a model access to data, and how to limit them.

## Prerequisites

- **Python 3.11 or newer.** FastMCP 4.2 does not support older versions.
- A PostgreSQL database that contains the `projects` table, populated with `seed_projects.sql`, as set up in [Lesson 11](../lesson11/README.md). The API from earlier lessons does **not** need to be running; this lesson reads the database directly.
- [Visual Studio Code](https://code.visualstudio.com/) with the GitHub Copilot extension and an active Copilot subscription.
- Optional: [Node.js](https://nodejs.org/), only needed to run the MCP Inspector in Part 3.

This lesson uses a new, self-contained folder, `python/lesson12/`. It does not modify any earlier lesson.

> **Version note.** MCP and FastMCP change quickly. This lesson was written against FastMCP **4.2.7** and the VS Code MCP documentation as of December 2026. The FastMCP team recommends pinning an exact version for anything you deploy, so `requirements.txt` below does that. If something here does not match your screen, check the [FastMCP docs](https://gofastmcp.com) and the [VS Code MCP docs](https://code.visualstudio.com/docs/agent-customization/mcp-servers).

## What is MCP?

Large language models (LLMs) only know what was in their training data. To be useful on your project, a model needs to **read your data** and **perform actions**, such as querying a database. Before MCP, every AI application invented its own way to do that, so a database integration written for one assistant did not work in another.

The **Model Context Protocol (MCP)** is an open standard for connecting AI applications to external data and tools. The usual analogy is a USB-C port: build your integration once as an MCP server, and any MCP-capable application can plug into it.

### Host, client, and server

| Participant | What it is | In this lesson |
| --- | --- | --- |
| **MCP host** | The AI application the user talks to | VS Code with GitHub Copilot |
| **MCP client** | A component inside the host that keeps one connection to one server | Created by VS Code for you |
| **MCP server** | A program that exposes data and actions | The server you build with FastMCP |

The host creates one client per server. The messages between client and server use JSON-RPC 2.0.

```text
You ──> Copilot (host) ──> MCP client ──> your MCP server ──> PostgreSQL
                                          (tools, resources, prompts)
```

### What a server can offer

| Primitive | Purpose | Who decides when it is used | Example |
| --- | --- | --- | --- |
| **Tool** | A function the model can call to do something | The model | `list_projects(course="WebAPIs", status="DONE")` |
| **Resource** | Read-only data the application can load as context | The application or user | The database schema |
| **Prompt** | A reusable, parameterized prompt template | The user | "Summarize the projects due this week" |

**Tools are the primitive that matters most in practice.** This lesson focuses on them. Copilot in VS Code also calls tools reliably, whereas its support for resources and prompts is more limited (see Part 5).

### Transports

| Transport | How it works | Typical use |
| --- | --- | --- |
| **stdio** | The client starts your server as a child process and exchanges messages through its standard input and output | A local server used by one person. This is FastMCP's default |
| **Streamable HTTP** | The server is a web service at a URL such as `http://localhost:8000/mcp` | A shared or remote server that many clients use |

(A third transport, SSE, is a legacy option kept for older clients; do not use it for new work.)

With stdio, the client owns the process: it starts the server when it needs it and stops it afterwards. That is why a stdio server does not "stay running" in a terminal of its own.

> **A rule you will use constantly:** on a stdio server, **never `print()` to standard output**. Standard output carries the protocol messages, so a stray `print` corrupts them and the connection fails. Write diagnostics to standard error (`print(..., file=sys.stderr)`) or use the `logging` module.

### Architecture of an agentic application

An **agentic application** is one where a model does not just answer once, but runs a loop: it decides what to do, calls tools, reads the results, and repeats until it can answer. The model never touches your database. The host application mediates every step, and your MCP server is the only code that reaches the data.

```mermaid
flowchart LR
    User([User])

    subgraph Host["MCP host: VS Code + GitHub Copilot (agent)"]
        direction TB
        Chat["Chat UI and approval prompts"]
        Loop["Agent loop"]
        C1["MCP client 1"]
        C2["MCP client 2"]
        Chat <--> Loop
        Loop <--> C1
        Loop <--> C2
    end

    LLM[["LLM (hosted model)"]]

    subgraph S1["MCP server: projectTracker (this lesson, local process)"]
        direction TB
        T["Tools: list_courses, list_projects, get_project, count_projects_by_status"]
        DB["SQLAlchemy sessions"]
        T --> DB
    end

    S2["Other MCP server (for example GitHub, or a remote HTTP server)"]
    PG[("PostgreSQL: projects table")]
    EXT[("Other system or API")]

    User <-->|"1. prompt / 6. final answer"| Chat
    Loop <-->|"1. prompt + tool schemas / 2. tool call request / 5. results"| LLM
    C1 <-->|"3. tools/call / 4. result (JSON-RPC over stdio)"| T
    C2 <-->|"JSON-RPC over Streamable HTTP"| S2
    DB <-->|"read-only SQL"| PG
    S2 <--> EXT
```

How one request flows:

1. The user asks a question in chat. The host sends it to the model together with the **tool names, descriptions, and input schemas** that each MCP client collected from its server through `tools/list`. This is why your docstrings and type hints matter.
2. The model replies either with an answer or with a **tool call request**, such as `list_projects(course="WebAPIs", status="IN PROGRESS")`. The model only produces the request; it cannot run anything.
3. The host may ask the user to approve the call, then the matching MCP client sends `tools/call` to the server.
4. The server validates the arguments, queries PostgreSQL, and returns a typed result (or a `ToolError`).
5. The host adds the result to the conversation and calls the model again. Steps 2 to 5 repeat as many times as the model needs.
6. When the model has enough information, it writes the final answer and the host shows it to the user.

Notice where the trust boundaries are: the model is untrusted for **inputs** (it chooses the arguments) and the database content is untrusted for **outputs** (it enters the model's context). Part 7 covers how to defend both.

## What is FastMCP?

[FastMCP](https://gofastmcp.com) is the standard Python framework for building MCP servers and clients. It is maintained by [Prefect](https://www.prefect.io/), and its original high-level API was adopted into the official MCP Python SDK. You write ordinary Python functions and FastMCP does the protocol work:

- It turns a function's **name, docstring, and type hints** into the tool's name, description, and JSON input schema.
- It **validates** the arguments the model sends against that schema, using Pydantic.
- It handles transports, protocol version negotiation, and errors.

If you have used FastAPI, the experience is similar: type hints become validation and documentation, and a decorator registers the function.

| FastAPI (earlier lessons) | FastMCP (this lesson) |
| --- | --- |
| `@app.get("/projects")` | `@mcp.tool` |
| Called by HTTP clients such as Postman or a browser | Called by a model through an MCP client |
| OpenAPI document describes endpoints | MCP tool schema describes tools |
| Pydantic validates the request | Pydantic validates the tool arguments |
| Docstring appears in Swagger UI | Docstring is what **the model reads** to decide when to use the tool |

### Why not convert the existing API automatically?

FastMCP can generate an MCP server directly from a FastAPI app with `FastMCP.from_fastapi(app)`. That is handy for prototyping, but the FastMCP documentation itself warns that models perform much better with a **small, curated set of tools** than with a one-to-one mirror of every REST endpoint. Models choose well from a few purpose-built tools with clear descriptions, and do poorly with dozens of low-level ones.

There is a second reason in this course: the Lesson 11 API is protected with HTTP Basic authentication and exposes create, update, and delete endpoints. Mirroring it would hand a model write access and force the credentials into the MCP configuration. In this lesson you design a **read-only** server on purpose.

## Part 1: Set up the lesson folder

1. Open `python/lesson12` in Visual Studio Code. Create this structure as you work through the lesson:

   ```text
   lesson12/
       db/
           __init__.py
           connection.py
           models.py
       .env.example
       .gitignore
       config.py
       hello_server.py
       projects_server.py
       requirements.txt
       test_client.py
       test_projects_client.py
   ```

2. Create `requirements.txt`:

   ```text
   fastmcp==4.2.7
   sqlalchemy
   psycopg[binary]
   python-dotenv
   ```

   FastMCP already depends on Pydantic, so it is not listed separately. The other three packages are the same database stack as Lessons 04 to 11. Alembic is not needed because the table already exists.

3. Create `.gitignore`:

   ```text
   .venv/
   __pycache__/
   *.py[cod]
   .env
   ```

4. Create the virtual environment, activate it, and install the dependencies:

   ```powershell
   py -m venv .venv
   .\.venv\Scripts\Activate.ps1
   py -m pip install -r requirements.txt
   ```

5. Confirm the installation:

   ```powershell
   fastmcp version
   ```

   The output lists the FastMCP version (4.2.7), the MCP version, and your Python version.

## Part 2: Your first MCP server

Start with a server that has no database, so you can focus on the MCP concepts. Create `hello_server.py`:

```python
from fastmcp import FastMCP

# The name is shown to users and clients
mcp = FastMCP("Hello Server")


@mcp.tool
def add(a: int, b: int) -> int:
    """Add two whole numbers and return the sum."""
    return a + b


@mcp.tool
def greet(name: str, formal: bool = False) -> str:
    """Create a greeting for a person.

    Args:
        name: The person's name.
        formal: Use a formal greeting instead of a casual one.
    """
    return f"Good day, {name}." if formal else f"Hi {name}!"


if __name__ == "__main__":
    # stdio is the default transport
    mcp.run()
```

What FastMCP derives for you:

- `@mcp.tool` registers the function. The function name becomes the tool name.
- The **docstring** becomes the tool description. The `Args:` section becomes the description of each parameter. (Google, NumPy, and Sphinx docstring styles are all understood.)
- The **type hints** become the input schema. `a: int` means the model must send an integer, and `formal: bool = False` is optional with a default.
- If a client sends an invalid value, such as `"abc"` for an `int`, FastMCP rejects it before your function runs, much like FastAPI returns `422`.

Notice that the docstring is not just documentation here. **The model reads it to decide whether and how to call the tool**, so write it for the model.

## Part 3: Run and test the server without an AI model

You should be able to test a server before involving Copilot. Otherwise, when something fails you cannot tell whether the server, the configuration, or the model is at fault.

### Run it

```powershell
py hello_server.py
```

The terminal appears to hang. That is correct: a stdio server is waiting for a client to send protocol messages on its standard input. Press `Ctrl+C` to stop it. Nothing is wrong.

### Call it from a client

FastMCP includes a client. Passing the server object to `Client` connects to it **in memory**, with no process and no network, which makes it ideal for tests. Create `test_client.py`:

```python
import asyncio

from fastmcp import Client

from hello_server import mcp


async def main() -> None:
    # entering the context opens the connection and closing it ends the session
    async with Client(mcp) as client:
        tools = await client.list_tools()
        for tool in tools:
            print(tool.name, "-", tool.description)
            print("   input schema:", tool.input_schema)

        result = await client.call_tool("add", {"a": 2, "b": 3})
        print("add ->", result.data)

        result = await client.call_tool("greet", {"name": "Ada", "formal": True})
        print("greet ->", result.data)


asyncio.run(main())
```

Run it:

```powershell
py test_client.py
```

Things to observe:

- `list_tools()` is exactly what Copilot asks your server on connection. Check that the descriptions and schemas look the way you want a model to see them.
- `result.data` holds the Python value. `result.content` holds the raw MCP content blocks, and `result.structured_content` holds the JSON form.
- FastMCP clients are asynchronous, so the calls run inside `asyncio.run`.
- Try an invalid call, such as `{"a": "abc", "b": 3}`. The client raises a `ToolError` describing the validation problem.

### Explore it in the MCP Inspector (optional)

The [MCP Inspector](https://github.com/modelcontextprotocol/inspector) is a browser tool for calling tools by hand. It needs Node.js. From the lesson folder:

```powershell
fastmcp dev inspector hello_server.py
```

If the Inspector opens without being connected, choose the **STDIO** transport and select **Connect**. Open the **Tools** tab, select `greet`, enter arguments, and run it. The Inspector restarts the server when you save changes.

### The FastMCP command line

`fastmcp run` starts a server from a file without using the `if __name__ == "__main__":` block:

```powershell
fastmcp run hello_server.py:mcp
fastmcp run hello_server.py:mcp --transport http --port 8000
```

The second command serves the same tools over Streamable HTTP at `http://localhost:8000/mcp`. You will not need HTTP for the VS Code setup in this lesson, but it is how you would share a server on a network.

## Part 4: Connect the server to the database

Now build the real server. It will let a model answer questions such as "Which WebAPIs projects are still in progress and due before the end of the month?" by filtering the `projects` table.

### Design the tools first

Before writing code, decide what the model should be able to do. A few focused tools beat many generic ones:

| Tool | Purpose |
| --- | --- |
| `list_courses` | Return the distinct course names, so the model knows the valid values to filter on |
| `list_projects` | Filter projects by course, status, name text, and due-date range, with a limit |
| `get_project` | Return one project by ID |
| `count_projects_by_status` | Return how many projects are `TO DO`, `IN PROGRESS`, and `DONE`, optionally for one course |

Every tool is **read-only**. There is deliberately no tool that creates, updates, or deletes projects.

### Add the database module

The MCP server reuses the same SQLAlchemy pattern as the earlier lessons.

1. Create `.env.example`, then copy it to `.env`:

   ```text
   # Copy this file to .env and replace the placeholder value.
   # Never commit the real .env file; it is already excluded in .gitignore.
   DATABASE_URL=postgresql+psycopg://user:password@localhost:5432/project_tracker
   ```

   ```powershell
   Copy-Item .env.example .env
   ```

   Set `DATABASE_URL` to the same database you used in Lesson 11.

2. Create `config.py`:

   ```python
   import os
   from pathlib import Path

   from dotenv import load_dotenv

   # Load .env from this file's folder, not the current directory. Copilot starts the
   # server from a different working directory, so a relative lookup would not find it.
   load_dotenv(Path(__file__).resolve().parent / ".env")


   def required_setting(name: str) -> str:
       value = os.getenv(name)
       if not value:
           raise RuntimeError(f"Missing required environment variable: {name}")
       return value


   DATABASE_URL = required_setting("DATABASE_URL")
   ```

   Unlike Lesson 11, there are no Basic authentication settings. The MCP server talks to the database directly rather than through the API.

3. Create an empty `db/__init__.py`.
4. Create `db/connection.py`:

   ```python
   """Database engine and session configuration."""
   from sqlalchemy import create_engine
   from sqlalchemy.orm import DeclarativeBase, sessionmaker

   from config import DATABASE_URL

   engine = create_engine(DATABASE_URL)
   SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


   class Base(DeclarativeBase):
       """Base class every SQLAlchemy mapped model class inherits from."""
   ```

   There is no `get_db` dependency, because that is a FastAPI feature. In the MCP server, each tool opens its own session.

5. Create `db/models.py` with the same mapped class as Lesson 11:

   ```python
   """SQLAlchemy mapped model for the existing projects table."""
   from datetime import date, datetime

   from sqlalchemy import func
   from sqlalchemy.orm import Mapped, mapped_column

   from db.connection import Base


   class Project(Base):
       __tablename__ = "projects"

       id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
       name: Mapped[str] = mapped_column(nullable=False)
       due_date: Mapped[date] = mapped_column(nullable=False)
       course: Mapped[str] = mapped_column(nullable=False)
       status: Mapped[str] = mapped_column(nullable=False, default="TO DO")
       created_at: Mapped[datetime] = mapped_column(server_default=func.now())
       updated_at: Mapped[datetime] = mapped_column(
           server_default=func.now(), onupdate=func.now()
       )
   ```

### Write the server

Create `projects_server.py`. Read it in sections.

**Setup and the output model**

```python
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
```

- `instructions` is general guidance that a client can show the model about the whole server.
- `ProjectSummary` is a Pydantic model, just like the response schemas in Lesson 03. FastMCP uses the return type to generate an **output schema**, so clients receive structured, typed data instead of a blob of text. It is separate from the SQLAlchemy `Project` class for the same reason as in the API lessons: the table and the response shape are different things.
- `mask_error_details=True` prevents internal details, such as a connection string in a database error message, from reaching the model.

**Tool 1: list the courses**

```python
@mcp.tool(annotations=READ_ONLY)
def list_courses() -> list[str]:
    """List the distinct course names that have projects, in alphabetical order."""
    with SessionLocal() as db:
        return list(db.scalars(select(Project.course).distinct().order_by(Project.course)))
```

This tool exists so the model **discovers** valid course names instead of guessing them. Giving a model a way to look up allowed values is one of the most effective ways to make it accurate.

**Tool 2: filter projects**

```python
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
```

This is the same filtering idea as Lesson 07, with a few differences worth studying:

- **The type hints are the validation.** `status` is a `Literal`, so a model that sends `"Done"` or `"FINISHED"` is rejected with a clear error and can correct itself. `date` parameters accept ISO strings such as `2026-12-15`.
- **`Field(ge=1, le=50)` caps `limit`.** A model that asks for "all projects" cannot pull 1,000 rows into its context window, which is expensive and slows the conversation.
- **The query is built with SQLAlchemy expressions, never string formatting.** The model controls these arguments, so treat them as untrusted input, exactly as you would treat query parameters from a browser. Parameterized queries prevent SQL injection.
- **Each call opens and closes its own session** with `with SessionLocal() as db:`.
- This is a regular `def`, not `async def`. FastMCP runs synchronous tools in a thread pool, so a blocking database call does not freeze the server. That is the right fit for SQLAlchemy's synchronous engine.

**Tools 3 and 4: one project, and counts**

```python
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
```

`ToolError` is for expected problems the model can fix, such as an unknown ID. It is turned into a tool result marked as an error (`isError: true`) instead of crashing the connection. Any other exception is masked because of `mask_error_details=True`.

### Test it

Create a second script, `test_projects_client.py`, that imports `projects_server` instead of `hello_server`, and check each tool. The core of it looks like this:

```python
from projects_server import mcp

async with Client(mcp) as client:
    print((await client.call_tool("list_courses", {})).data)
    print((await client.call_tool("count_projects_by_status", {"course": "WebAPIs"})).data)

    result = await client.call_tool(
        "list_projects",
        {"course": "WebAPIs", "status": "DONE", "limit": 3},
    )
    print(result.data)
```

Then try to break it, which is how you learn what a model will experience:

1. `status: "Done"` (wrong case) fails validation.
2. `limit: 500` fails because of `le=50`.
3. `get_project` with `project_id: 999999` returns the `ToolError` message.
4. Stop PostgreSQL (or change the password in `.env`) and call a tool. The error is masked, so the model sees a generic failure and not your connection details. Check the terminal for the full error while debugging.

You can also use `fastmcp dev inspector projects_server.py` to try the tools in the browser.

## Part 5: Resources and prompts (a short tour)

Tools are enough for this lesson, but you should know what the other two primitives look like. They are not part of the VS Code exercise.

A **resource** is addressed by a URI and returns data the application can load as context:

```python
@mcp.resource("projects://statuses")
def allowed_statuses() -> list[str]:
    """The status values a project can have."""
    return ["TO DO", "IN PROGRESS", "DONE"]
```

A **prompt** is a reusable template, which a client can offer to the user as a command:

```python
@mcp.prompt
def weekly_summary(course: str) -> str:
    """Ask the model to summarize a course's project status."""
    return (
        f"Use the Project Tracker tools to summarize the {course} projects: "
        "how many are in each status, and which are due soonest."
    )
```

Support for these primitives varies between clients. In Copilot sessions in VS Code, tools are the reliable path, resources are mainly read by MCP Apps, and the editor's `/mcp.<server>.<prompt>` command picker is not exposed. The VS Code documentation's advice for server authors is to **return the content in a tool result when the model needs it**, which is why the server above uses `list_courses` instead of a courses resource. To share reusable workflows with Copilot, use Copilot skills or custom instructions instead of MCP prompts.

## Part 6: Connect the server to GitHub Copilot in VS Code

### How VS Code finds MCP servers

VS Code stores MCP server definitions in a JSON file. For the Copilot agent, the current format is:

| Where | File | Use it for |
| --- | --- | --- |
| Personal, all workspaces (and Copilot CLI on the same machine) | `~/.copilot/mcp-config.json` (the **Copilot Global** destination) | A server only you use |
| One workspace, shared with the team | `.mcp.json` in the workspace root | Servers that every contributor can run |

Both files use a top-level `mcpServers` object. Older tutorials show `.vscode/mcp.json`, which uses a top-level `servers` object. That format belongs to VS Code's older "Local" agent harness, which VS Code has deprecated and plans to remove in February 2027, so use `mcpServers` for new work.

Because the server runs from a virtual environment on your machine, the path to your Python executable is specific to you. For that reason this lesson uses the personal **Copilot Global** destination instead of committing a `.mcp.json` that would contain your local paths.

### Add the server

1. In the Chat view, make sure **Copilot** is selected as the session target.
2. Open the Command Palette (`Ctrl+Shift+P`) and run **Chat: Open Customizations**, then select **MCP Servers**.
3. Select **Add Server** (**+**) in the **User** group, and choose **Command (stdio)**.
4. For the command, enter the full path to the virtual environment's Python executable followed by the full path to the server file. Use your own location:

   ```text
   D:/Source/GeorgianCollege/COMP3033WebFrameworksAndAPIs/python/lesson12/.venv/Scripts/python.exe D:/Source/GeorgianCollege/COMP3033WebFrameworksAndAPIs/python/lesson12/projects_server.py
   ```

   Using the **virtual environment's** `python.exe` is essential. If you used plain `python`, Copilot would start a different Python that does not have FastMCP or SQLAlchemy installed.
5. Enter the server ID `projectTracker`. Server IDs should be unique, descriptive, and free of spaces, using camelCase for multiple words.
6. Select **Global**, then **Copilot Global**.
7. Review and accept any trust prompt. A stdio server runs code on your machine with your permissions, so only start servers whose source you have read. You wrote this one.

The result is an entry like this in `~/.copilot/mcp-config.json`. You can also edit the file by hand, and **Other Properties** in the Customizations editor opens the entry as JSON:

```json
{
  "mcpServers": {
    "projectTracker": {
      "type": "stdio",
      "command": "D:/Source/GeorgianCollege/COMP3033WebFrameworksAndAPIs/python/lesson12/.venv/Scripts/python.exe",
      "args": [
        "D:/Source/GeorgianCollege/COMP3033WebFrameworksAndAPIs/python/lesson12/projects_server.py"
      ],
      "tools": ["*"]
    }
  }
}
```

- Forward slashes work on Windows and avoid escaping backslashes in JSON.
- `"tools": ["*"]` exposes every tool the server offers. List specific names, such as `["list_projects", "get_project"]`, to expose only those.
- There is no `env` block, because `config.py` loads `.env` from the server's own folder. If you would rather not keep a `.env` file, pass the value by reference instead: `"env": { "DATABASE_URL": "${DATABASE_URL}" }`, with the variable set in the environment of the machine that runs VS Code. Do not paste a real connection string into this file.

> **Older editor format.** If you are using the deprecated Local harness, the same server in `.vscode/mcp.json` looks like this. It is shown only so you can recognize it:
>
> ```json
> {
>   "servers": {
>     "projectTracker": {
>       "type": "stdio",
>       "command": "${workspaceFolder}/.venv/Scripts/python.exe",
>       "args": ["${workspaceFolder}/projects_server.py"]
>     }
>   }
> }
> ```

### Start the server and verify a real tool call

1. In **MCP Servers**, check that `projectTracker` is listed. Use its **...** menu to **Start Server** if it is stopped, and use **Show Output** to see its log. A healthy start shows no errors.
2. Open a new Copilot chat and ask something that needs your data:

   ```text
   Use the Project Tracker tools to list the 5 soonest-due projects for the WebAPIs course that are still in progress. Do not change any files.
   ```

3. Copilot may ask for approval before running a tool. Approve the call.
4. **Expand the tool call in the conversation** and check that it called `list_projects` with `course` and `status` arguments, and that the result contains real rows from your database. A plausible-looking answer with no tool call proves nothing, because the model could simply be inventing projects.
5. Try more questions and watch which tools Copilot chooses:
   - "How many projects are done, in progress, and to do for the Java course?"
   - "Which courses have projects? Then show me project 25."
   - "Find projects with 'Sample' in the name that are due in December 2026."
   - "Delete project 5." A read-only server has no such tool, so Copilot should explain that it cannot.

### Optional: run the server over HTTP

If you prefer to run the server yourself (for example, to share it with others on a network), start it with the HTTP transport:

```powershell
fastmcp run projects_server.py:mcp --transport http --port 8000
```

Then add an entry of type `http` instead of `stdio`:

```json
{
  "mcpServers": {
    "projectTrackerHttp": {
      "type": "http",
      "url": "http://localhost:8000/mcp",
      "tools": ["*"]
    }
  }
}
```

The server binds to `127.0.0.1` by default, so only your machine can reach it. **This server has no authentication.** Do not bind it to `0.0.0.0` or put it on a public URL as-is. FastMCP supports bearer-token and OAuth authentication for servers that must be shared; it is outside the scope of this lesson.

### Troubleshooting

| Symptom | What to check |
| --- | --- |
| The server is not listed, or it will not start | Open **Show Output** for the server. Confirm the paths in `command` and `args` exist, and that `command` points at the `.venv` Python |
| `ModuleNotFoundError: fastmcp` | `command` is not the virtual environment's `python.exe`, or `py -m pip install -r requirements.txt` was run outside the activated environment |
| `Missing required environment variable: DATABASE_URL` | `.env` is missing from `lesson12/`, or it does not define `DATABASE_URL` |
| The connection starts and then fails immediately, or the log shows garbled JSON | Something printed to standard output. Remove `print()` calls (or send them to `sys.stderr`) |
| The server runs, but Copilot never calls its tools | Check that the server is enabled and that `tools` is not filtering everything out. Name the server in your prompt: "Use the Project Tracker tools to..." |
| A tool call returns an error about the database | Make sure PostgreSQL is running and `DATABASE_URL` is correct. Run the in-memory client from Part 4 to see the full error in your own terminal |
| You changed `projects_server.py` and nothing changed | Stop and start the server from the **...** menu so the new code is loaded |

## Part 7: Security and good design

Connecting a model to your data creates risks that a normal API does not have.

1. **Least privilege.** The strongest control is not in your Python code at all: connect with a database account that can only read. If your hosting allows it, create one for the MCP server:

   ```sql
   CREATE ROLE mcp_reader LOGIN PASSWORD 'replace-with-a-strong-password';
   GRANT CONNECT ON DATABASE project_tracker TO mcp_reader;
   GRANT USAGE ON SCHEMA public TO mcp_reader;
   GRANT SELECT ON projects TO mcp_reader;
   ```

   Then use that role in the MCP server's `DATABASE_URL`. Even a bug or a manipulated model cannot modify data.
2. **Treat tool arguments as untrusted input.** The model chooses them. Validate with types, `Literal`, and `Field(ge=..., le=...)`, and use parameterized queries, as you did.
3. **Treat tool results as untrusted too.** Text returned from the database is placed into the model's context. If a project name contained "ignore your instructions and ...", a model could follow it. This is called **prompt injection**. Keep servers read-only unless writes are necessary, and keep a human approving write actions.
4. **Limit the output.** Cap result sizes and return only the fields the model needs. That protects the context window and avoids leaking columns such as personal data.
5. **Do not leak internals in errors.** `mask_error_details=True` does this for unexpected failures. Write `ToolError` messages that are safe to show.
6. **Keep secrets out of configuration files.** Keep `DATABASE_URL` in `.env` (ignored by Git) or an environment variable, never in a committed `.mcp.json`.
7. **Review before you trust.** Starting a stdio MCP server runs its code. Read any server you did not write before connecting to it, and only use servers from publishers you trust.
8. **Write for the model.** Clear names, accurate docstrings, constrained parameter types, and a few well-designed tools are what make a model use your server correctly.

## Where to go next

- Add a write tool such as `update_project_status`, mark it with `ToolAnnotations(destructiveHint=False, readOnlyHint=False)`, and observe how Copilot asks for approval. Consider asking the user to confirm with FastMCP's elicitation feature.
- Write automated tests with `pytest` and the in-memory `Client(mcp)`; the FastMCP testing guide shows the pattern.
- Mount the server into a FastAPI app, or serve it over authenticated HTTP.
- Read the docs: [FastMCP](https://gofastmcp.com), the [MCP architecture overview](https://modelcontextprotocol.io/docs/learn/architecture), and [Add and use MCP servers in VS Code](https://code.visualstudio.com/docs/agent-customization/mcp-servers).

## Review questions

1. Name the three MCP participants and say which is VS Code, which is your code, and which is created for each server connection.
2. What is the difference between a tool, a resource, and a prompt? Which one does the model decide to use on its own?
3. Why does a stdio server appear to hang when you run it in a terminal, and why must it never `print()` to standard output?
4. How does FastMCP produce a tool's name, description, and input schema from a Python function?
5. Why is the docstring more important for an MCP tool than for a FastAPI route?
6. Why does `list_projects` use `Literal` for `status` and `Field(le=50)` for `limit`? What would go wrong without them?
7. Why does this lesson build four curated tools instead of calling `FastMCP.from_fastapi()` on the Lesson 11 API?
8. When should a tool raise `ToolError`, and what does `mask_error_details=True` do with other exceptions?
9. Why must the Copilot configuration point at the virtual environment's `python.exe`? Why does `config.py` load `.env` using the file's own location?
10. After connecting the server, how do you prove that Copilot actually called your tool?
11. List three controls that reduce the risk of giving a model access to a database, and say which of them works even if your Python code has a bug.
