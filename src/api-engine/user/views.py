# Create your views here.
#
# SPDX-License-Identifier: Apache-2.0
#
import logging
from typing import Optional
import uuid

from drf_yasg.utils import swagger_auto_schema
from rest_framework import viewsets, status
from rest_framework.decorators import action
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.permissions import IsAuthenticated
from rest_framework_simplejwt.authentication import JWTAuthentication

from api.common import err, ok
from api.common.response import make_response_serializer

from common.serializers import PageQuerySerializer
from user.serializers import (
    UserCreateBody,
    UserID,
    UserList,
    UserPasswordUpdate, UserInfo,
)
from api.utils.common import with_common_response
from user.models import UserProfile

LOG = logging.getLogger(__name__)


class UserViewSet(viewsets.ViewSet):
    permission_classes = [IsAuthenticated]

    @staticmethod
    def _require_admin(request: Request) -> Optional[Response]:
        """Return a 403 response if the authenticated user is not an admin."""
        if not getattr(request.user, "is_admin", False):
            return Response(
                status=status.HTTP_403_FORBIDDEN,
                data=err("Admin role required."),
            )
        return None

    @swagger_auto_schema(
        operation_summary="List users in the current organization",
        query_serializer=PageQuerySerializer(),
        responses=with_common_response(
            {status.HTTP_200_OK: make_response_serializer(UserList)}
        ),
    )
    def list(self, request: Request) -> Response:
        serializer = PageQuerySerializer(data=request.GET)
        p = serializer.get_paginator(UserProfile.objects.filter(organization=request.user.organization))
        return Response(
            status=status.HTTP_200_OK,
            data=ok(UserList({
                "total": p.count,
                "data": UserInfo(
                    p.get_page(serializer.data['page']).object_list,
                    many=True
                ).data,
            }).data),
        )

    @swagger_auto_schema(
        operation_summary="Create a user in the current organization",
        request_body=UserCreateBody,
        responses=with_common_response(
            {status.HTTP_201_CREATED: make_response_serializer(UserID)}
        ),
    )
    def create(self, request: Request) -> Response:
        denied = self._require_admin(request)
        if denied is not None:
            return denied
        serializer = UserCreateBody(data=request.data, context={"organization": request.user.organization})
        serializer.is_valid(raise_exception=True)
        user = serializer.save()
        return Response(
            status=status.HTTP_201_CREATED,
            data=ok(UserID(user).data),
        )

    @swagger_auto_schema(
        operation_summary="Delete a user in the current organization",
        responses=with_common_response(
            {status.HTTP_204_NO_CONTENT: "No Content"}
        )
    )
    def destroy(self, request: Request, pk: Optional[str] = None) -> Response:
        denied = self._require_admin(request)
        if denied is not None:
            return denied

        try:
            user_id = uuid.UUID(str(pk))
        except (TypeError, ValueError):
            return Response(
                status=status.HTTP_400_BAD_REQUEST,
                data=err("Invalid user ID."),
            )

        try:
            user = UserProfile.objects.get(
                organization=request.user.organization,
                id=user_id,
            )
        except UserProfile.DoesNotExist:
            return Response(
                status=status.HTTP_404_NOT_FOUND,
                data=err("User not found."),
            )

        user.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)

    @swagger_auto_schema(
        method="PUT",
        operation_summary="Update the current user's password",
        request_body=UserPasswordUpdate,
        responses=with_common_response({status.HTTP_204_NO_CONTENT: "No Content"}),
    )
    @action(
        methods=["PUT"],
        detail=False,
        url_path="password",
        # JWT only: an API key must not be able to set the account password,
        # or a leaked key could take over the account and outlive its revocation.
        authentication_classes=[JWTAuthentication],
    )
    def password(self, request: Request) -> Response:
        serializer = UserPasswordUpdate(data=request.data, context={"request": request})
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(status=status.HTTP_204_NO_CONTENT)

    @swagger_auto_schema(
        method="GET",
        operation_summary="Get the current user",
        responses=with_common_response({status.HTTP_200_OK: make_response_serializer(UserInfo)}),
    )
    @action(
        methods=["GET"],
        detail=False,
        url_path="profile",
    )
    def profile(self, request: Request) -> Response:
        return Response(
            status=status.HTTP_200_OK,
            data=ok(UserInfo(request.user).data),
        )
