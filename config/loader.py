"""YAML configuration mechanics shared by tools, independent of domain models."""

from __future__ import annotations

import logging
import os
import re
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

from .errors import ConfigError, ConfigValidationError

logger = logging.getLogger(__name__)


def expand_vars(text: str, variables: Mapping[str, str] | None = None) -> str:
    """
    Expand environment variables in text.

    Supports:
    - $VAR or ${VAR} - expand to environment variable value
    - ${VAR:-default} - use default if VAR is not set
    - ${VAR:?error} - raise error if VAR is not set

    Args:
        text: Text with potential environment variables

    Returns:
        Text with environment variables expanded
    """

    variables = os.environ if variables is None else variables

    # Pattern for ${VAR:-default} and ${VAR:?error}
    def replace_var(match):
        var_expr = match.group(1)
        match var_expr:
            case expr if ":-" in expr:  # ${VAR:-default}
                var_name, default = expr.split(":-", 1)
                return variables.get(var_name, default)

            case expr if ":?" in expr:  # ${VAR:?error}
                var_name, error_msg = expr.split(":?", 1)
                value = variables.get(var_name)
                if value is None:
                    raise ValueError(f"Required environment variable {var_name} is not set: {error_msg}")
                return value

            case _:
                # Simple ${VAR} or $VAR
                return variables.get(var_expr, f"${{{var_expr}}}")  # Keep original if not found

    # Replace ${VAR}, ${VAR:-default}, ${VAR:?error}
    text = re.sub(r"\$\{([^}]+)\}", replace_var, text)

    # Replace simple $VAR (word characters only)
    text = re.sub(r"\$(\w+)", lambda m: variables.get(m.group(1), m.group(0)), text)

    return text


def resolve_reference_path(path: str, root_data: dict[str, Any]) -> Any:
    """
    Resolve a dot-separated path reference from root configuration data.

    Args:
        path: Dot-separated path (e.g., "models.default_chat.provider")
        root_data: Root configuration dictionary

    Returns:
        Value at the specified path

    Raises:
        ConfigError: If the path cannot be resolved
    """
    parts = path.split(".")
    current = root_data

    for i, part in enumerate(parts):
        if not isinstance(current, dict):
            partial_path = ".".join(parts[: i + 1])
            raise ConfigError(f"Cannot resolve reference '&{path}': '{partial_path}' is not a dict, got {type(current).__name__}")

        if part not in current:
            partial_path = ".".join(parts[: i + 1])
            available_keys = list(current.keys())
            raise ConfigError(
                f"Cannot resolve reference '&{path}': Key '{part}' not found in '{'.'.join(parts[:i]) or 'root'}'. Available keys: {available_keys}"
            )

        current = current[part]

    return current


INLINE_REFERENCE_PATTERN = re.compile(r"\$\{&([^}]+)\}")


def resolve_references(data: Any, root_data: dict[str, Any], *, strict: bool = True) -> Any:
    """
    Recursively resolve all reference values in configuration data.

    Reference syntax: "&path.to.value" where path starts from root.

    Args:
        data: Configuration data to process (dict, list, or scalar)
        root_data: Root configuration dictionary for resolving references

    Returns:
        Configuration data with all references resolved

    Raises:
        ConfigError: If any reference cannot be resolved
    """
    if isinstance(data, dict):
        # Recursively process dictionary values
        result = {}
        for key, value in data.items():
            resolved_key = resolve_references(key, root_data, strict=strict) if isinstance(key, str) else key
            result[resolved_key] = resolve_references(value, root_data, strict=strict)
        return result

    elif isinstance(data, list):
        # Recursively process list items
        return [resolve_references(item, root_data, strict=strict) for item in data]

    elif isinstance(data, str):
        # Check if this is a reference string
        if data.startswith("&"):
            ref_path = data[1:]  # Remove the '&' prefix
            try:
                resolved_value = resolve_reference_path(ref_path, root_data)
                logger.debug("Resolved reference &%s", ref_path)
                return resolved_value
            except ConfigError as e:
                if not strict:
                    return data
                # Re-raise with original reference for better error messages
                raise ConfigError(f"Failed to resolve reference '{data}': {e}") from e

        def replace_inline_reference(match: re.Match[str]) -> str:
            ref_path = match.group(1)
            try:
                resolved_value = resolve_reference_path(ref_path, root_data)
            except ConfigError:
                if not strict:
                    return match.group(0)
                raise
            if isinstance(resolved_value, (dict, list)):
                raise ConfigError(f"Inline reference '&{ref_path}' must resolve to a scalar")
            return str(resolved_value)

        return INLINE_REFERENCE_PATTERN.sub(replace_inline_reference, data)

    else:
        # Other types (int, float, bool, None, etc.) return as-is
        return data


def normalize_path(path: str) -> str:
    """Normalize and expand path with environment variables and user home directory"""
    if not (path := path.strip()):
        return path
    return os.path.abspath(os.path.expandvars(os.path.expanduser(path)))


@dataclass(frozen=True)
class SectionOverride:
    """``import:`` 列表里靠后的文件盖掉了靠前文件的一个取值。"""

    path: str
    previous: Any
    current: Any
    fragment: int

    def describe(self) -> str:
        return f"{self.path}: {self.previous!r} -> {self.current!r} (第 {self.fragment + 1} 个导入片段)"


def _is_overlay_path(path: str) -> bool:
    """``x-*``（import 方注入的 overlay，如 ``prompts.x-defaults``）与 ``__*``
    （loader 自己写的来源标注）本来就期望逐文件不同，不算「被覆盖」。

    判断要看**整条路径**：被覆盖的叶子叫 ``group_name``，``x-defaults`` 在路径中间。
    """
    return any(segment.startswith(("x-", "__")) for segment in path.split("."))


def deep_merge_dicts(
    base: dict[str, Any],
    override: dict[str, Any],
    *,
    overrides: list[SectionOverride] | None = None,
    path: str = "",
    fragment: int = 0,
) -> dict[str, Any]:
    """
    Deep merge two dictionaries.

    Values from 'override' dict take precedence over values from 'base' dict.
    For nested dictionaries, performs recursive merge.

    Args:
        base: Base dictionary
        override: Override dictionary (takes precedence)

    Returns:
        Merged dictionary

    传入 ``overrides`` 时，把「后来的片段盖掉了前面已有的**标量**取值」记下来。
    ``x-*``（import 方注入的 overlay，如 prompts.x-defaults）与 ``__*``（loader 自己写的
    来源标注）本来就期望逐文件不同，不算覆盖。
    """
    result = dict(base)

    for key, value in override.items():
        where = f"{path}.{key}" if path else key
        if key in result and isinstance(result[key], dict) and isinstance(value, dict):
            # Recursively merge nested dictionaries
            result[key] = deep_merge_dicts(result[key], value, overrides=overrides, path=where, fragment=fragment)
        else:
            # Override value (including lists, primitives, etc.)
            if overrides is not None and key in result and result[key] != value and not _is_overlay_path(where):
                overrides.append(SectionOverride(path=where, previous=result[key], current=value, fragment=fragment))
            result[key] = value

    return result


def load_yaml_file(path: Path, *, variables: Mapping[str, str] | None = None) -> dict[str, Any]:
    """Load and parse YAML file with environment variable expansion"""

    # Validate file exists and format
    if not path.exists():
        raise FileNotFoundError(f"Configuration file not found: {path}")
    if not path.is_file():
        raise FileNotFoundError(f"Configuration path is not a file: {path}")
    if (suffix := path.suffix.lower()) not in (".yaml", ".yml"):
        raise ConfigError(f"Unsupported config file format: {suffix}")

    try:
        # Read the whole file content
        text = path.read_text(encoding="utf-8")

        # Expand environment variables
        text = expand_vars(text, variables)

        # Load YAML file
        data = yaml.safe_load(text)

    except Exception as e:
        raise ConfigError(f"Failed to parse configuration file '{path}': {e}") from e

    if data is None:
        return {}

    # Check the base type of the config
    if not isinstance(data, dict):
        raise ConfigError(f"Configuration root must be a mapping (dict), got: {type(data).__name__}")
    return data


def absolutize_file_references(data: Any, base_dir: Path) -> Any:
    """Resolve @file paths before merging fragments from different directories."""
    if isinstance(data, dict):
        return {key: absolutize_file_references(value, base_dir) for key, value in data.items()}
    if isinstance(data, list):
        return [absolutize_file_references(item, base_dir) for item in data]
    if isinstance(data, str) and data.startswith("@"):
        reference = data[1:]
        if reference and not os.path.isabs(reference):
            return "@" + str(base_dir / reference)
    return data


def _resolve_import_path(config_path: str, base_dir: Path, variables: Mapping[str, str] | None = None) -> Path:
    path = Path(os.path.expanduser(expand_vars(config_path.strip(), variables)))
    return (path if path.is_absolute() else base_dir / path).resolve()


def _annotate_sources(data: dict[str, Any], source_path: Path, sections: tuple[str, ...], *, overwrite: bool = False) -> dict[str, Any]:
    for name in sections:
        section = data.get(name)
        fragments = section if isinstance(section, list) else [section]
        replace_source = overwrite and isinstance(section, dict)
        for fragment in fragments:
            if isinstance(fragment, dict):
                if replace_source:
                    fragment["__config_dir"] = str(source_path.parent)
                    fragment["__config_file"] = str(source_path)
                else:
                    fragment.setdefault("__config_dir", str(source_path.parent))
                    fragment.setdefault("__config_file", str(source_path))
    return data


def _group_imported_documents(documents: list[dict[str, Any]]) -> dict[str, Any]:
    """Group equal top-level keys; values imported from a path list stay ordered lists."""
    result: dict[str, Any] = {}
    for document in documents:
        for key, value in document.items():
            values = value if isinstance(value, list) else [value]
            result.setdefault(key, []).extend(values)
    return result


def process_imports(
    data: Any,
    base_dir: Path,
    import_stack: tuple[Path, ...] = (),
    *,
    variables: Mapping[str, str] | None = None,
    source_sections: tuple[str, ...] = (),
) -> Any:
    """Recursively replace ``import`` directives with the referenced YAML content."""
    if isinstance(data, list):
        return [process_imports(item, base_dir, import_stack, variables=variables, source_sections=source_sections) for item in data]
    if not isinstance(data, dict):
        return data

    local = {
        key: process_imports(value, base_dir, import_stack, variables=variables, source_sections=source_sections)
        for key, value in data.items()
        if key != "import"
    }
    if "import" not in data:
        return resolve_references(local, local, strict=False)

    import_value = data["import"]
    is_list = isinstance(import_value, list)
    if isinstance(import_value, str):
        import_paths = [import_value]
    elif is_list:
        import_paths = import_value
    else:
        raise ConfigValidationError(f"'import' must be a string or list of strings, got: {type(import_value).__name__}")

    documents: list[dict[str, Any]] = []
    for config_path in import_paths:
        if not isinstance(config_path, str) or not config_path.strip():
            raise ConfigValidationError(f"'import' paths must be non-empty strings, got: {config_path!r}")
        imported_path = _resolve_import_path(config_path, base_dir, variables)
        if imported_path in import_stack:
            chain = " -> ".join(str(path) for path in (*import_stack, imported_path))
            raise ConfigValidationError(f"Circular import detected: {chain}")

        logger.info("Importing YAML configuration: %s", imported_path)
        imported = absolutize_file_references(load_yaml_file(imported_path, variables=variables), imported_path.parent)
        imported = process_imports(
            imported, imported_path.parent, (*import_stack, imported_path), variables=variables, source_sections=source_sections
        )
        documents.append(_annotate_sources(imported, imported_path, source_sections, overwrite=True))

    imported_data = _group_imported_documents(documents) if is_list else documents[0]
    if not local:
        return resolve_references(imported_data, imported_data, strict=False)
    if not is_list:
        # Nested list imports defer section merging; a scalar wrapper must append its overlay, not erase those fragments.
        for key, value in local.items():
            inherited = imported_data.get(key)
            if isinstance(value, dict) and isinstance(inherited, list) and inherited and all(isinstance(item, dict) for item in inherited):
                local[key] = [*inherited, value]
        merged = deep_merge_dicts(imported_data, local)
        return resolve_references(merged, merged, strict=False)

    for key, value in local.items():
        if key not in imported_data:
            imported_data[key] = value
        else:
            imported_data[key].extend(value if isinstance(value, list) else [value])
    return resolve_references(imported_data, imported_data, strict=False)


def load_yaml_with_imports(path: Path, *, variables: Mapping[str, str] | None = None, source_sections: tuple[str, ...] = ()) -> dict[str, Any]:
    """Load one YAML file and recursively expand imports relative to each declaring file."""
    resolved_path = path.resolve()
    data = process_imports(
        load_yaml_file(resolved_path, variables=variables),
        resolved_path.parent,
        (resolved_path,),
        variables=variables,
        source_sections=source_sections,
    )
    return _annotate_sources(data, resolved_path, source_sections)


def merge_imported_sections(data: dict[str, Any], *, overrides: list[SectionOverride] | None = None) -> dict[str, Any]:
    """Merge root mapping fragments in order, optionally recording overwritten values."""
    result: dict[str, Any] = {}
    for key, value in data.items():
        if isinstance(value, list) and value and all(isinstance(item, dict) for item in value):
            merged: dict[str, Any] = {}
            for index, item in enumerate(value):
                merged = deep_merge_dicts(merged, item, overrides=overrides, path=key, fragment=index)
            result[key] = merged
        else:
            result[key] = value
    return result


def validate_file_references(data: Any, base_dir: Path, path_prefix: str = "") -> list[str]:
    """
    Recursively validate all @file references in configuration data.

    Args:
        data: Configuration data to validate (dict, list, or scalar)
        base_dir: Base directory for resolving relative file paths
        path_prefix: Current path in the config tree (for error messages)

    Returns:
        List of error messages for missing files
    """
    errors = []

    if isinstance(data, dict):
        # Check if this dict has __config_dir metadata (from embedded config)
        current_base_dir = base_dir
        if "__config_dir" in data:
            current_base_dir = Path(data["__config_dir"])

        # Recursively check all values
        for key, value in data.items():
            if key.startswith("__"):
                continue  # Skip metadata fields
            new_prefix = f"{path_prefix}.{key}" if path_prefix else key
            errors.extend(validate_file_references(value, current_base_dir, new_prefix))

    elif isinstance(data, list):
        # Recursively check list items
        for idx, item in enumerate(data):
            new_prefix = f"{path_prefix}[{idx}]"
            errors.extend(validate_file_references(item, base_dir, new_prefix))

    elif isinstance(data, str):
        # Check if this is a file reference
        if data.startswith("@"):
            file_path = data[1:]  # Remove @ prefix

            # Resolve relative to base_dir
            if not os.path.isabs(file_path):
                file_path = os.path.join(str(base_dir), file_path)

            # Check if file exists
            if not os.path.isfile(file_path):
                errors.append(f"  {path_prefix}: File not found: {data} (resolved to: {file_path})")

    return errors


@dataclass(frozen=True)
class ConfigDocument:
    """Expanded configuration data and the scalar values replaced by imports."""

    path: Path
    data: dict[str, Any]
    overrides: list[SectionOverride]


def load_config_document(
    config_path: str | Path, *, variables: Mapping[str, str] | None = None, source_sections: tuple[str, ...] = ()
) -> ConfigDocument:
    """Expand imports and references, merge sections, and validate referenced files."""
    path = Path(normalize_path(str(config_path)))
    overrides: list[SectionOverride] = []
    data = merge_imported_sections(load_yaml_with_imports(path, variables=variables, source_sections=source_sections), overrides=overrides)
    data = resolve_references(data, data)
    errors = validate_file_references(data, path.parent)
    if errors:
        raise ConfigValidationError("File reference validation failed:\n" + "\n".join(errors))
    return ConfigDocument(path=path, data=data, overrides=overrides)
