from pypdf import PdfReader
from langchain_text_splitters import RecursiveCharacterTextSplitter


def extract_text(pdf_path: str) -> list[dict]:
    """Extract text from each page of a PDF.

    Returns list of {text, page_number} dicts (1-indexed pages).
    """
    reader = PdfReader(pdf_path)
    pages = []
    for i, page in enumerate(reader.pages):
        text = page.extract_text() or ""
        if text.strip():
            pages.append({"text": text, "page_number": i + 1})
    return pages


def chunk_documents(pages: list[dict], filename: str) -> list[dict]:
    """Split extracted pages into overlapping chunks with metadata.

    Returns list of {text, metadata: {source, page}} dicts.
    """
    splitter = RecursiveCharacterTextSplitter(
        chunk_size=1000,
        chunk_overlap=200,
    )

    chunks = []
    for page in pages:
        splits = splitter.split_text(page["text"])
        for split_text in splits:
            chunks.append({
                "text": split_text,
                "metadata": {
                    "source": filename,
                    "page": page["page_number"],
                },
            })
    return chunks
