"""Shared YAML loading, recursive imports, references, and override diagnostics."""

from .errors import ConfigError, ConfigValidationError
from .loader import (
    ConfigDocument,
    SectionOverride,
    absolutize_file_references,
    deep_merge_dicts,
    expand_values,
    expand_vars,
    load_config_document,
    load_yaml_file,
    load_yaml_with_imports,
    merge_imported_sections,
    normalize_path,
    process_imports,
    resolve_reference_path,
    resolve_references,
    save_yaml_file,
    validate_file_references,
)

__all__ = [
    "ConfigDocument",
    "ConfigError",
    "ConfigValidationError",
    "SectionOverride",
    "absolutize_file_references",
    "deep_merge_dicts",
    "expand_values",
    "expand_vars",
    "load_config_document",
    "load_yaml_file",
    "load_yaml_with_imports",
    "merge_imported_sections",
    "normalize_path",
    "process_imports",
    "resolve_reference_path",
    "resolve_references",
    "save_yaml_file",
    "validate_file_references",
]
