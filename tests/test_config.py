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


def test_deferred_expansion_preserves_literal_values(tmp_path):
    from clikit.config import expand_values, load_yaml_file, save_yaml_file

    raw = {"nested": ["${VALUE}", 123, True, "$UNKNOWN"], "$KEY": "${VALUE}"}
    path = tmp_path / "nested/config.yaml"
    save_yaml_file(path, raw)
    assert load_yaml_file(path, expand_variables=False) == raw
    root = tmp_path / "config.yaml"
    root.write_text("import: $DIR/config.yaml\n")
    variables = {"DIR": "nested", "VALUE": '@file: "text" # $KEY', "KEY": "ignored"}
    doc = load_config_document(root, variables=variables, expand_variables=False)
    assert doc.data == raw
    expanded = expand_values(doc.data, variables=variables)
    assert expanded == {"nested": [variables["VALUE"], 123, True, "$UNKNOWN"], "$KEY": variables["VALUE"]}
    assert doc.data == raw


@pytest.mark.parametrize("password", ["@missing", "&missing", "${&missing}"])
def test_literal_keys_in_imported_documents(tmp_path, password):
    (tmp_path / "source.yml").write_text(f'db:\n  password: "{password}"\n')
    path = tmp_path / "config.yaml"
    path.write_text("import: source.yml\n")
    doc = load_config_document(path, literal_keys=("password",), expand_variables=False)
    assert doc.data["db"]["password"] == password
