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


def test_pg_port_waits_for_a_single_local_mapping(monkeypatch):
    read = Mock(side_effect=["null", "[]", '[{"HostIp":"127.0.0.1","HostPort":"52391"}]'])
    monkeypatch.setattr(dev, "docker", read)
    pause = Mock()
    monkeypatch.setattr(dev.time, "sleep", pause)
    assert dev.database_port("private") == 52391
    assert pause.call_count == 2
    assert all(call.args[:2] == ("inspect", "private") for call in read.call_args_list)


def test_linux_service_waits_for_its_own_binding(monkeypatch):
    read = Mock(side_effect=["null", '[{"HostIp":"127.0.0.1","HostPort":"51439"}]'])
    monkeypatch.setattr(dev, "docker", read)
    pause = Mock()
    monkeypatch.setattr(dev.time, "sleep", pause)
    assert dev.loopback_port("test-app", 7310) == 51439
    pause.assert_called_once_with(0.25)
    assert len(read.call_args_list) == 2
    for call in read.call_args_list:
        assert call.args == (
            "inspect",
            "test-app",
            "--format",
            '{{json (index .NetworkSettings.Ports "7310/tcp")}}',
        )


def test_missing_port_stops(monkeypatch):
    read = Mock(return_value="null")
    monkeypatch.setattr(dev, "docker", read)
    monkeypatch.setattr(dev.time, "sleep", Mock())
    with pytest.raises(RuntimeError, match="not been published"):
        dev.database_port("private")
    assert read.call_count == 12


@pytest.mark.parametrize(
    "reply",
    [
        "invalid",
        "{}",
        "[null]",
        '[{"HostIp":"0.0.0.0","HostPort":"54000"}]',
        '[{"HostIp":"127.0.0.1","HostPort":"54000"},{"HostIp":"127.0.0.1","HostPort":"54001"}]',
        '[{"HostIp":"127.0.0.1","HostPort":"65536"}]',
        '[{"HostIp":"127.0.0.1","HostPort":"0"}]',
        '[{"HostIp":"127.0.0.1","HostPort":"80a"}]',
        '[{"HostIp":"127.0.0.1","HostPort":5432}]',
    ],
)
def test_refuse_unsafe_port_without_retry(monkeypatch, reply):
    read = Mock(return_value=reply)
    monkeypatch.setattr(dev, "docker", read)
    with pytest.raises(RuntimeError):
        dev.database_port("private")
    read.assert_called_once()
