import io
from pathlib import Path
from unittest.mock import MagicMock, patch
from PIL import Image
from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)

def test_settings_get_endpoints():
    response = client.get("/api/settings")
    assert response.status_code == 200
    data = response.json()
    assert "ocr_engine" in data
    assert "default_model" in data
    assert "datalab_api_key_masked" in data
    assert "has_datalab_key" in data

def test_settings_update_engine_and_datalab_key(tmp_path, monkeypatch):
    test_config_file = tmp_path / "user_config.json"
    monkeypatch.setattr("app.config.CONFIG_FILE", test_config_file)

    payload = {
        "ocr_engine": "datalab",
        "datalab_api_key": "dl_test_secret_12345"
    }
    response = client.post("/api/settings", json=payload)
    assert response.status_code == 200
    res = response.json()
    assert res.get("success") is True
    assert res.get("ocr_engine") == "datalab"

    # Verify GET /api/settings returns masked key
    get_res = client.get("/api/settings")
    assert get_res.status_code == 200
    cfg = get_res.json()
    assert cfg["ocr_engine"] == "datalab"
    assert "2345" in cfg["datalab_api_key_masked"]
    assert "secret" not in cfg["datalab_api_key_masked"]

def test_datalab_test_endpoint_invalid_key():
    with patch("datalab_sdk.DatalabClient.list_files", side_effect=Exception("Invalid API key")):
        resp = client.post("/api/datalab/test", json={"api_key": "bad_key"})
        assert resp.status_code == 200
        data = resp.json()
        assert data["valid"] is False
        assert "Invalid API key" in data["error"]

def test_datalab_test_endpoint_valid_key():
    with patch("datalab_sdk.DatalabClient.list_files", return_value={"files": []}):
        resp = client.post("/api/datalab/test", json={"api_key": "good_key"})
        assert resp.status_code == 200
        data = resp.json()
        assert data["valid"] is True
        assert "success" in data["message"].lower() or "valida" in data["message"].lower() or "connessione" in data["message"].lower()

def test_single_page_ocr_routes_engine():
    # Create test image in doc manager
    img = Image.new("RGB", (200, 100), color=(255, 255, 255))
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    buf.seek(0)

    upload_resp = client.post(
        "/api/upload",
        files={"file": ("page.png", buf, "image/png")},
        data={"dpi": 150}
    )
    assert upload_resp.status_code == 200
    doc_id = upload_resp.json()["document"]["doc_id"]

    with patch("app.ocr_engine.OcrEngine.recognize_image", return_value={
        "success": True,
        "markdown": "# Mocked Title",
        "raw_output": "# Mocked Title",
        "duration_seconds": 0.5
    }) as mock_rec:
        resp = client.post(
            f"/api/document/{doc_id}/page/1/ocr",
            json={"engine": "datalab", "prompt": "<image>document parsing."}
        )
        assert resp.status_code == 200
        assert mock_rec.called
        assert mock_rec.call_args.kwargs.get("engine") == "datalab"
