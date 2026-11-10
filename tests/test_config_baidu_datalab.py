import pytest
import os
import json
from pathlib import Path
from app.config import (
    DEFAULT_CONFIG,
    DEFAULT_MODEL,
    PROMPT_PRESETS,
    load_user_config,
    save_user_config,
    get_masked_api_key
)

def test_default_config_uses_baidu_and_datalab():
    assert "frob/unlimited-ocr" in DEFAULT_MODEL or "unlimited-ocr" in DEFAULT_MODEL.lower()
    assert DEFAULT_CONFIG["default_engine"] == "baidu"
    assert "frob/unlimited-ocr" in DEFAULT_CONFIG["default_model"] or "unlimited-ocr" in DEFAULT_CONFIG["default_model"].lower()
    assert "datalab_api_key" in DEFAULT_CONFIG

def test_prompt_presets_adapted_for_baidu():
    # Il prompt di default non deve contenere il vecchio formato GLM-4V
    assert PROMPT_PRESETS["text"]["prompt"] in ("<image>document parsing.", "document parsing.", "")

def test_get_masked_api_key():
    assert get_masked_api_key("") == ""
    assert get_masked_api_key(None) == ""
    masked = get_masked_api_key("dl-1234567890abcdef1234567890")
    assert masked.startswith("dl-")
    assert masked.endswith("890")
    assert "***" in masked
    assert "1234567890abcdef" not in masked

def test_save_and_load_user_config_engine_and_key(tmp_path, monkeypatch):
    test_config_file = tmp_path / "config.json"
    monkeypatch.setattr("app.config.CONFIG_FILE", test_config_file)
    
    save_user_config({
        "default_engine": "datalab",
        "datalab_api_key": "test-key-12345"
    })
    
    loaded = load_user_config()
    assert loaded["default_engine"] == "datalab"
    assert loaded["datalab_api_key"] == "test-key-12345"
