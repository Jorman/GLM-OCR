import json
import base64
from pathlib import Path
from typing import Dict, Any, List, Optional
import httpx

class MockByteStream(httpx.AsyncByteStream):
    def __init__(self, lines: List[bytes]):
        self.lines = lines

    async def __aiter__(self):
        for line in self.lines:
            yield line

class FakeOllamaTransport(httpx.AsyncBaseTransport):
    """
    Simula Ollama per il livello 'replay' deterministico.
    Risponde all'endpoint /api/generate riproducendo i flussi di token reali
    registrati per ciascuna golden page.
    """
    def __init__(self, fixtures_dir: Optional[Path] = None):
        if fixtures_dir is None:
            fixtures_dir = Path(__file__).parent / "fixtures" / "golden_pages"
        self.fixtures_dir = Path(fixtures_dir)
        self.b64_to_page: Dict[str, int] = {}
        
        # Indicizza le immagini delle golden page presenti nelle fixture
        for png_file in self.fixtures_dir.glob("p*.png"):
            try:
                pn = int(png_file.stem[1:])
                b64 = base64.b64encode(png_file.read_bytes()).decode("utf-8")
                self.b64_to_page[b64] = pn
            except ValueError:
                continue

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        url_path = request.url.path
        if url_path == "/api/tags":
            body = json.dumps({"models": [{"name": "glm-ocr:latest"}]}).encode("utf-8")
            return httpx.Response(status_code=200, content=body)

        if url_path == "/api/generate":
            try:
                body = json.loads(request.content.decode("utf-8"))
            except Exception:
                body = {}
                
            images = body.get("images", [])
            page_num = None
            if images:
                page_num = self.b64_to_page.get(images[0])

            if page_num is None:
                return httpx.Response(
                    status_code=404,
                    content=b'{"error": "Immagine non trovata tra le golden fixtures"}'
                )

            fixture_file = self.fixtures_dir / f"p{page_num}_stream.json"
            if not fixture_file.exists():
                return httpx.Response(
                    status_code=404,
                    content=f'{{"error": "Fixture p{page_num}_stream.json non trovata"}}'.encode("utf-8")
                )

            chunks = json.loads(fixture_file.read_text(encoding="utf-8"))
            lines = [json.dumps(c).encode("utf-8") + b"\n" for c in chunks]
            return httpx.Response(status_code=200, stream=MockByteStream(lines))

        return httpx.Response(status_code=404, content=b'{"error": "Not Found"}')
