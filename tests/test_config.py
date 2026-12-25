import pytest

from clikit.config import (
    ConfigError,
    ConfigValidationError,
    SectionOverride,
    expand_vars,
    load_config_document,
)


def test_nested_imports_and_overrides(tmp_path):
    base = tmp_path / "base"
    base.mkdir()
    (base / "file.txt").write_text("sample")
    (base / "one.yaml").write_text('app: {file: "@file.txt", port: 80}\n')
    (tmp_path / "two.yaml").write_text("app: {port: 8080}\n")
    (tmp_path / "list.yaml").write_text("import: [base/one.yaml, two.yaml]\n")
    path = tmp_path / "config.yaml"
    path.write_text('import: list.yaml\napp: {host: "$HOST"}\nport: "&app.port"\nurl: "${&app.host}:${&app.port}"\n')
    doc = load_config_document(path, variables={"HOST": "localhost"})
    assert doc.path == path
    assert doc.data["app"]["file"] == "@" + str(base / "file.txt")
    assert doc.data["port"] == 8080
    assert doc.data["url"] == "localhost:8080"
    assert doc.overrides == [SectionOverride("app.port", 80, 8080, 1)]


def test_environment_and_source_metadata(tmp_path, monkeypatch):
    monkeypatch.setenv("STAGE", "local")
    path = tmp_path / "config.yml"
    path.write_text('app: {stage: "${STAGE:-test}"}\n')
    assert load_config_document(path).data == {"app": {"stage": "local"}}
    app = load_config_document(path, variables={}, source_sections=("app",)).data["app"]
    assert app == {"stage": "test", "__config_file": str(path), "__config_dir": str(tmp_path)}
    with pytest.raises(ValueError, match="required"):
        expand_vars("${STAGE:?required}", {})


@pytest.mark.parametrize("content, error", [
    ("import: config.yaml", ConfigValidationError),
    ('file: "@missing.txt"', ConfigValidationError),
    ('key: "&missing"', ConfigError),
    ("import: missing.yaml", FileNotFoundError),
])
def test_invalid_config(tmp_path, content, error):
    path = tmp_path / "config.yaml"
    path.write_text(content)
    with pytest.raises(error):
        load_config_document(path)
