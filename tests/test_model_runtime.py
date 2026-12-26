"""Release check for the optional, machine-local llama.cpp configuration."""

import json
from unittest.mock import Mock

from app.product import model_runtime as runtime


def test_model_paths_are_optional_and_environment_takes_precedence(
    tmp_path, monkeypatch
):
    config = tmp_path / "model-paths.json"
    monkeypatch.setattr(runtime, "LOCAL_PATHS", config)
    monkeypatch.setattr(runtime, "MODEL_URL", "http://127.0.0.1:8080/v1")
    for key in (
        "AGENTGATE_LLAMA_SERVER",
        "AGENTGATE_GGUF",
        "AGENTGATE_AUTOSTART_MODEL",
    ):
        monkeypatch.delenv(key, raising=False)
    launch = Mock()
    monkeypatch.setattr(runtime.subprocess, "Popen", launch)
    assert runtime.start_local() is None
    for data in ("broken", "[]", '{"server":"app.exe","model":"weights.gguf"}'):
        config.write_text(data, encoding="utf-8")
        assert runtime.start_local() is None
    server = tmp_path / "llama-server.exe"
    model = tmp_path / "model.gguf"
    config.write_text(
        json.dumps({"server": str(server), "model": str(model)}), encoding="utf-8"
    )
    assert runtime._model_paths() == (server, model)
    replacement = tmp_path / "alternate.gguf"
    monkeypatch.setenv("AGENTGATE_GGUF", str(replacement))
    assert runtime._model_paths() == (server, replacement)
    assert runtime.start_local() is None
    launch.assert_not_called()
