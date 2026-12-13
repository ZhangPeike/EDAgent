"""Domain errors mapped to CLI exit codes.

Exit-code contract (mirrors design §9 note):
  0  pass
  1  domain failure (schema/evidence-gate rejection, or error-severity finding)
  2  usage / IO / parse error
  3  command not implemented in this slice
"""


class HwagentError(Exception):
    """Base domain error -> exit code 1."""

    exit_code = 1


class SchemaError(HwagentError):
    """A document failed JSON-Schema validation."""


class EvidenceError(HwagentError):
    """Provenance missing or a non-executable evidence level used as a constraint."""


class UsageError(HwagentError):
    """Bad arguments / unreadable input."""

    exit_code = 2


class UnsupportedRequest(HwagentError):
    """A request outside the supported circuit/interface envelope -> exit 1."""


class DesignError(HwagentError):
    """The deterministic design build produced an invalid board -> exit 1."""


class VerifyError(HwagentError):
    """Verification failed -> exit 1."""


class NotImplementedInSlice(HwagentError):
    """A §9 command that this slice does not implement yet."""

    exit_code = 3
