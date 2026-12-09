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
