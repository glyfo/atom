"""The guards of the runtime core, re-exported for the code that has not moved to factory_core yet."""

from factory_core.safety import (  # noqa: F401
    CorruptRecordError,
    InvalidIdentifierError,
    read_json_object,
    validate_identifier,
    write_text_atomic,
)
