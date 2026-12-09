# Connectivity test for my hello server
import asyncio
from fastmcp import Client
from hello_server import mcp

# Create a main() function to run the test
# It will create a client, connect to the server, and call the two functions defined in the server.
async def main():
    async with Client(mcp) as client:
        # List the tools to confirm the info is correct
        tools = await client.list_tools()
        for tool in tools:
            print(f"Tool: {tool.name}, Description: {tool.description}")
            print(f"Schema: {tool.input_schema}")

        # Call the add_numbers function
        result = await client.call_tool("add_numbers", { "x": 5, "y": 7 })
        print(f"add_numbers(5, 7) = {result.data}") 
        
        # Call the greet_user function with formal tone
        result = await client.call_tool("greet_user", { "name": "Alice", "formal": True })
        print(f"greet_user('Alice', formal=True) = {result.data}")
        
# Run the test client
asyncio.run(main())