from typing import Annotated
from fastmcp import FastMCP
from fastmcp.server.auth.providers.bearer import BearerAuthProvider, RSAKeyPair
from mcp import ErrorData, McpError
from mcp.server.auth.provider import AccessToken
from mcp.types import INTERNAL_ERROR, INVALID_PARAMS, TextContent
from pydantic import BaseModel, AnyUrl, Field
import markdownify
import readabilipy
from pathlib import Path
from pypdf import PdfReader
import time

class SimpleBearerAuthProvider(BearerAuthProvider):
    """
    A simple BearerAuthProvider that does not require any specific configuration.
    It allows any valid bearer token to access the MCP server.
    For a more complete implementation that can authenticate dynamically generated tokens,
    please use `BearerAuthProvider` with your public key or JWKS URI.
    """

    def __init__(self, token: str):
        k = RSAKeyPair.generate()
        super().__init__(
            public_key=k.public_key, jwks_uri=None, issuer=None, audience=None
        )
        self.token = token

    async def load_access_token(self, token: str) -> AccessToken | None:
        if token == self.token:
            return AccessToken(
                token=token,
                client_id="unknown",
                scopes=[],
                expires_at=None,  # No expiration for simplicity
            )
        return None



# ---- 🔐 Config ----
TOKEN = "dd45842d59b4"  # Replace with your token
MY_NUMBER = "919899605927"  # Format: countrycode + number (no +)

# ---- 🧰 Tool Descriptions ----
class RichToolDescription(BaseModel):
    description: str
    use_when: str
    side_effects: str | None

ResumeToolDescription = RichToolDescription(
    description="Serve your resume in plain markdown.",
    use_when="When asked for your resume; this returns raw markdown, no formatting.",
    side_effects=None,
)

FetchToolDescription = RichToolDescription(
    description="Fetch a URL and return its content.",
    use_when="When a user provides a URL to fetch.",
    side_effects="Returns content of a requested webpage.",
)

# ---- 🚀 MCP Server ----
mcp = FastMCP("My MCP Server", auth=SimpleBearerAuthProvider(TOKEN))

# ---- 📄 Resume Tool ----
@mcp.tool(description=ResumeToolDescription.model_dump_json())
async def resume() -> str:
    try:
        resume_path = Path("kkresumenew.pdf")
        if not resume_path.exists():
            return "<error>Resume file not found.</error>"

        reader = PdfReader(str(resume_path))
        text = ""
        for page in reader.pages:
            page_text = page.extract_text()
            if page_text:
                text += page_text + "\n"

        if not text.strip():
            return "<error>Could not extract text from resume.</error>"

        markdown_text = markdownify.markdownify(text, heading_style="ATX")
        return markdown_text.strip()
    except Exception as e:
        return f"<error>Failed to read resume: {e}</error>"

# ---- ☑️ Validate Tool ----
@mcp.tool
async def validate() -> str:
    return MY_NUMBER

# ---- 🌐 Fetch Tool ----
class Fetch:
    IGNORE_ROBOTS_TXT = True
    USER_AGENT = "Puch/1.0 (Autonomous)"

    @classmethod
    async def fetch_url(cls, url: str, user_agent: str, force_raw: bool = False) -> tuple[str, str]:
        """
        Fetch the URL and return the content in a form ready for the LLM, as well as a prefix string with status information.
        """
        from httpx import AsyncClient, HTTPError

        async with AsyncClient() as client:
            try:
                response = await client.get(
                    url,
                    follow_redirects=True,
                    headers={"User-Agent": user_agent},
                    timeout=30,
                )
            except HTTPError as e:
                raise McpError(ErrorData(code=INTERNAL_ERROR, message=f"Failed to fetch {url}: {e!r}"))

            if response.status_code >= 400:
                raise McpError(ErrorData(code=INTERNAL_ERROR, message=f"Failed to fetch {url} - status code {response.status_code}"))

            page_raw = response.text

        content_type = response.headers.get("content-type", "")
        is_html = "<html" in page_raw[:100] or "text/html" in content_type or not content_type

        if is_html and not force_raw:
            return cls.extract_content_from_html(page_raw), ""

        return page_raw, f"Content type {content_type} cannot be simplified. Returning raw:\n"

    @staticmethod
    def extract_content_from_html(html: str) -> str:
        """Extract and convert HTML content to Markdown format.

        Args:
            html: Raw HTML content to process

        Returns:
            Simplified markdown version of the content
        """
        result = readabilipy.simple_json.simple_json_from_html_string(html, use_readability=True)
        if not result["content"]:
            return "<error>Page failed to be simplified</error>"
        return markdownify.markdownify(result["content"], heading_style="ATX")

@mcp.tool(description=FetchToolDescription.model_dump_json())
async def fetch(
    url: Annotated[AnyUrl, Field(description="URL to fetch")],
    max_length: Annotated[int, Field(default=5000, gt=0, lt=1000000, description="Maximum number of characters to return.")] = 5000,
    start_index: Annotated[int, Field(default=0, ge=0, description="On return output starting at this character index, useful if a previous fetch was truncated and more context is required.")] = 0,
    raw: Annotated[bool, Field(default=False, description="Get the actual HTML content if the requested page, without simplification.")] = False,
) -> list[TextContent]:
    """Fetch a URL and return its content."""
    url_str = str(url).strip()
    if not url:
        raise McpError(ErrorData(code=INVALID_PARAMS, message="URL is required"))

    content, prefix = await Fetch.fetch_url(url_str, Fetch.USER_AGENT, force_raw=raw)
    original_length = len(content)

    if start_index >= original_length:
        content = "<error>No more content available.</error>"
    else:
        truncated = content[start_index:start_index + max_length]
        if not truncated:
            content = "<error>No more content available.</error>"
        else:
            content = truncated
            if len(truncated) == max_length and (original_length > start_index + len(truncated)):
                next_start = start_index + len(truncated)
                content += f"\n\n<error>Content truncated. Call the fetch tool with a start_index of {next_start} to get more content.</error>"

    return [TextContent(type="text", text=f"{prefix}Contents of {url}:\n{content}")]

# ---- 🔄 Server Entrypoint ----
async def main():
    await mcp.run_async("streamable-http", host="0.0.0.0", port=8085)

if __name__ == "__main__":
    import asyncio
    asyncio.run(main())
