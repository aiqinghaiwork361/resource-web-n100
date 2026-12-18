"""JSON serialization helpers shared by API and cache services."""
import datetime
import decimal


def json_default(value):
    """Convert common database values unsupported by stdlib json to primitives."""
    if isinstance(value, (datetime.datetime, datetime.date, datetime.time)):
        return value.isoformat()
    if isinstance(value, datetime.timedelta):
        return value.total_seconds()
    if isinstance(value, decimal.Decimal):
        return float(value)
    if isinstance(value, (bytes, bytearray)):
        return value.decode("utf-8", "replace")
    return str(value)
