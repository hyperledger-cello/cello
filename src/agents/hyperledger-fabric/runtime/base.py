# SPDX-License-Identifier: Apache-2.0

from abc import ABC, abstractmethod
from typing import Any, Dict

from node.enums import NodeType


class NodeNotFoundError(Exception):
    """Raised when a Fabric node does not exist in the active runtime backend."""


class RuntimeBackend(ABC):
    """Abstract orchestration backend for Hyperledger Fabric nodes."""

    @abstractmethod
    def get_node_status(self, node_name: str) -> str:
        """Return the runtime status of a node (e.g. 'running', 'exited')."""

    @abstractmethod
    def get_node_logs(self, node_name: str, tail: int = 200) -> str:
        """Return the last `tail` lines of logs from a node."""

    @abstractmethod
    def create_node(
        self,
        node_type: NodeType,
        node_name: str,
        image: str,
        command: str,
        environment: Dict[str, Any],
    ) -> None:
        """Create and start a Fabric peer or orderer node."""

    def peer_config_overrides(self) -> Dict[str, Any]:
        """Return backend-specific key/value overrides for core.yaml."""
        return {}

    def prepare_chaincode_env(self, fabric_version: str) -> None:
        """Perform any backend-specific preparation before chaincode install."""
