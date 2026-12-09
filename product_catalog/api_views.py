"""Session-authenticated DRF adapters for the existing form-based catalog."""
import json
from django.middleware.csrf import get_token
from rest_framework.decorators import api_view, authentication_classes, renderer_classes, permission_classes
from rest_framework.authentication import SessionAuthentication
from rest_framework.permissions import AllowAny
from rest_framework.renderers import JSONRenderer
from rest_framework.response import Response
from rest_framework import serializers


class CsrfSerializer(serializers.Serializer):
    token = serializers.CharField(read_only=True)


@api_view(["GET"])
@renderer_classes([JSONRenderer])
def csrf(request):
    response = Response(CsrfSerializer({"token": get_token(request)}).data)
    response["Cache-Control"] = "private, no-store"
    return response


def endpoint(view, methods):
    @api_view(methods)
    @renderer_classes([JSONRenderer])
    @authentication_classes([SessionAuthentication])
    @permission_classes([AllowAny])
    def dispatch(request, **kwargs):
        # Domain views enforce ownership and accept form-encoded POST fields.
        result = view(request._request, **kwargs)
        try:
            response = Response(json.loads(result.content), status=result.status_code)
        except ValueError:
            response = Response({"error": {"id": "invalid_response", "message": "Respons server tidak valid."}},
                                status=502)
        if "Retry-After" in result:
            response["Retry-After"] = result["Retry-After"]
        response["Cache-Control"] = "private, no-store"
        return response
    return dispatch
