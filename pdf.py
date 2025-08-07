from PyPDF2 import PdfReader

@mcp.tool(description=ResumeToolDescription.model_dump_json())
async def resume() -> str:
    try:
        resume_path = Path("kkresumenew.pdf")  # Make sure your resume is in the same directory
        if not resume_path.exists():
            return "<error>Resume file not found.</error>"

        reader = PdfReader(str(resume_path))
        text = ""
        for page in reader.pages:
            text += page.extract_text() + "\n"

        if not text.strip():
            return "<error>Could not extract text from resume.</error>"

        markdown_text = markdownify.markdownify(text, heading_style="ATX")
        return markdown_text.strip()

    except Exception as e:
        return f"<error>Failed to read resume: {e}</error>"
