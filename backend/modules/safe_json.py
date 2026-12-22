"""The API's JSON answers, safe for names that are not valid UTF-8."""
import json

from fastapi.responses import JSONResponse


class SafeJSONResponse(JSONResponse):
    """
    A process name, path or mount point can be any bytes. Python keeps the invalid ones
    as "lone surrogates", which cannot be encoded and would turn the answer into a 500.
    Replacing them here, on the finished JSON text, covers every endpoint and also
    dictionary keys.
    """

    def render(self, content) -> bytes:
        # The same settings as JSONResponse; only `errors` differs: bad characters become "?".
        text = json.dumps(content, ensure_ascii=False, allow_nan=False, indent=None,
                          separators=(",", ":"))
        return text.encode("utf-8", errors="replace")
