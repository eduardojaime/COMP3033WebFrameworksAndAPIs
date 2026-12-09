# Simple MCP server without DB connection
# Import MCP server class
from fastmcp import FastMCP

# Create MCP server instance
mcp = FastMCP("Simple server that exposes two functions for testing.")

# Define tools
# Adds two numbers and returns the result
@mcp.tool
def add_numbers(x: int, y: int) -> int:
    """Adds two numbers and returns the result as integer."""
    return x + y
    
# Greets user with a message template
@mcp.tool
def greet_user(name: str, formal: bool = False) -> str:
    """Greets user with a message template. It can be formal or informal.
    
    Args:
        name (str): The name of the user to greet.
        formal (bool, optional): Whether to use a formal greeting. Defaults to False.
    """
    if formal:
        return f"Good day, {name}. It is a pleasure to meet you."
    else:
        return f"Hi {name}! Nice to meet you."


# Code to run the server
if __name__ == "__main__":
    # run as stdio transport
    mcp.run()