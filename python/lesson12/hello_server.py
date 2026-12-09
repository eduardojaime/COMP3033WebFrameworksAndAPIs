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
