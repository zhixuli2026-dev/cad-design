from unittest.mock import Mock

import pytest

import dev


def test_one_minio_writer_per_checkout(tmp_path):
    with (
        dev.exclusive_checkout(tmp_path),
        pytest.raises(RuntimeError, match="already in use"),
        dev.exclusive_checkout(tmp_path),
    ):
        raise AssertionError("A second writer acquired the same checkout")
    with dev.exclusive_checkout(tmp_path):
        assert (tmp_path / "launcher.lock").is_file()


def test_refuse_unknown_db_on_reconnect(monkeypatch):
    fake = Mock(
        side_effect=[
            "0123456789ab",
            "/another-app postgres:16-alpine archive=/var/lib/postgresql/data",
        ]
    )
    monkeypatch.setattr(dev, "docker", fake)
    with pytest.raises(RuntimeError, match="unrecognized"):
        dev.existing_database("cad-design-local", "local")
    assert [call.args[0] for call in fake.call_args_list] == ["ps", "inspect"]


def test_open_existing_server_without_starting_another(tmp_path, monkeypatch):
    monkeypatch.setattr(dev, "ROOT", tmp_path)
    (tmp_path / ".data").mkdir()
    (tmp_path / ".data/service-7310.run").write_text("local", encoding="ascii")
    monkeypatch.setattr(dev, "ready", lambda port: port == 7310)
    launch = Mock()
    monkeypatch.setattr(dev.webbrowser, "open", launch)
    monkeypatch.setattr("sys.argv", ["dev.py", "--open"])
    dev.main()
    launch.assert_called_once_with("http://127.0.0.1:7310/")
