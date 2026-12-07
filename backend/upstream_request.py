"""Load upstream request types without consuming this application's CLI flags."""
import sys
_arguments=sys.argv
try:
    sys.argv=sys.argv[:1]
    from lightrag.api.routers.query_routes import QueryRequest
finally:
    sys.argv=_arguments
