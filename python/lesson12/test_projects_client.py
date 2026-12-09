import asyncio

from fastmcp import Client
from fastmcp.exceptions import ToolError

from projects_server import mcp


async def attempt(client: Client, tool: str, arguments: dict) -> None:
    """Call a tool that is expected to fail and show what a model would see."""
    try:
        await client.call_tool(tool, arguments)
        print(f"{tool}({arguments}) -> unexpectedly succeeded")
    except ToolError as error:
        print(f"{tool}({arguments}) -> ToolError: {error}")


async def main() -> None:
    async with Client(mcp) as client:
        for tool in await client.list_tools():
            print(tool.name, "-", tool.description)

        print((await client.call_tool("list_courses", {})).data)
        print((await client.call_tool("count_projects_by_status", {"course": "WebAPIs"})).data)

        result = await client.call_tool(
            "list_projects",
            {"course": "WebAPIs", "status": "DONE", "limit": 3},
        )
        print(result.data)

        # Things a model might get wrong
        await attempt(client, "list_projects", {"status": "Done"})
        await attempt(client, "list_projects", {"limit": 500})
        await attempt(client, "get_project", {"project_id": 999999})


asyncio.run(main())
