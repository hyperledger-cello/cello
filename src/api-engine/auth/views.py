import logging
from typing import Union

from django.contrib.auth import authenticate
from django.core.exceptions import ValidationError
from drf_yasg.utils import swagger_auto_schema
from rest_framework import viewsets, status
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework_simplejwt.exceptions import TokenError
from rest_framework_simplejwt.tokens import AccessToken
from rest_framework_simplejwt.views import TokenObtainPairView, TokenVerifyView

from api.common import err, ok
from api.common.response import make_response_serializer
from api.utils.common import with_common_response
from auth.serializers import RegisterBody, RegisterResponse, LoginBody, LoginSuccessBody, TokenVerifyRequest
from user.models import UserProfile
from user.serializers import UserInfo

LOG = logging.getLogger(__name__)


class RegisterViewSet(viewsets.ViewSet):
    @swagger_auto_schema(
        operation_summary="Create an organization and Register its first administrator",
        request_body=RegisterBody,
        responses=with_common_response(
            {status.HTTP_201_CREATED: make_response_serializer(RegisterResponse)}
        ),
    )
    def create(self, request: Request) -> Response:
        serializer = RegisterBody(data=request.data)
        serializer.is_valid(raise_exception=True)

        organization = serializer.save()
        response = RegisterResponse(data={
            "id": organization.id,
            "msg": organization.name
        })
        response.is_valid(raise_exception=True)
        return Response(
            data=ok(response.data),
            status=status.HTTP_201_CREATED,
        )


class CelloTokenObtainPairView(TokenObtainPairView):
    @swagger_auto_schema(
        operation_summary="User Login",
        request_body=LoginBody,
        responses=with_common_response(
            {status.HTTP_200_OK: make_response_serializer(LoginSuccessBody)}
        ),
    )
    def post(self, request: Request, *args, **kwargs):
        serializer = LoginBody(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = authenticate(
            request,
            username=serializer.validated_data["email"],
            password=serializer.validated_data["password"],
        )
        if user is None:
            return Response(
                status=status.HTTP_401_UNAUTHORIZED,
            )

        return Response(
            data=ok(LoginSuccessBody({
                "token": str(AccessToken.for_user(user)),
                "user": UserInfo(user).data,
            }).data),
            status=status.HTTP_200_OK,
        )


class CelloTokenVerifyView(TokenVerifyView):
    @swagger_auto_schema(
        operation_summary="Verify User Token",
        request_body=TokenVerifyRequest,
        responses=with_common_response(
            {status.HTTP_200_OK: LoginSuccessBody}
        ),
    )
    def post(self, request, *args, **kwargs):
        serializer = TokenVerifyRequest(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            access_token = AccessToken(
                token=serializer.validated_data["token"],
            )
            user_id = access_token.get("user_id")
            if user_id is None:
                raise KeyError("user_id")
            user = UserProfile.objects.get(pk=user_id, is_active=True)
        except (
            TokenError,
            KeyError,
            ValueError,
            ValidationError,
            UserProfile.DoesNotExist,
        ):
            LOG.exception("invalid token error")
            return Response(
                data=err(msg="invalid token"),
                status=status.HTTP_400_BAD_REQUEST)

        return Response(
            data=ok(LoginSuccessBody({
                "token": str(access_token.token),
                "user": UserInfo(user).data,
            }).data),
            status=status.HTTP_200_OK,
        )
