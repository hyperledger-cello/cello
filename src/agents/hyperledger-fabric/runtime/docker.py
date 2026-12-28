# SPDX-License-Identifier: Apache-2.0

from typing import Any, Dict, Optional

import docker

from node.enums import NodeType
from runtime.base import NodeNotFoundError, RuntimeBackend


class DockerRuntime(RuntimeBackend):
    """Docker-based orchestration backend using the local Docker socket."""

    def __init__(
        self,
        client: Optional[docker.DockerClient] = None,
        base_url: str = "unix:///var/run/docker.sock",
        network: str = "cello-net",
    ) -> None:
        self._client = client
        self._base_url = base_url
        self._network = network

    @property
    def client(self) -> docker.DockerClient:
        if self._client is None:
            self._client = docker.DockerClient(self._base_url)
        return self._client

    def get_node_status(self, node_name: str) -> str:
        try:
            return self.client.containers.get(node_name).status
        except docker.errors.NotFound as exc:
            raise NodeNotFoundError(str(exc)) from exc

    def get_node_logs(self, node_name: str, tail: int = 200) -> str:
        try:
            container = self.client.containers.get(node_name)
        except docker.errors.NotFound as exc:
            raise NodeNotFoundError(str(exc)) from exc
        raw = container.logs(tail=tail, timestamps=False)
        if isinstance(raw, bytes):
            return raw.decode("utf-8", errors="replace")
        return str(raw)

    def peer_config_overrides(self) -> Dict[str, Any]:
        return {
            "vm_docker_hostConfig_NetworkMode": "cello_net",
            "vm_endpoint": "unix:///host/var/run/docker.sock",
        }

    def create_node(
        self,
        node_type: NodeType,
        node_name: str,
        image: str,
        command: str,
        environment: Dict[str, Any],
    ) -> None:
        env = dict(environment)
        if node_type == NodeType.PEER:
            env.setdefault("CORE_VM_ENDPOINT", "unix:///host/var/run/docker.sock")
            env.setdefault("CORE_VM_DOCKER_HOSTCONFIG_NETWORKMODE", self._network)

        self.client.containers.run(
            image,
            command,
            detach=True,
            tty=True,
            stdin_open=True,
            network=self._network,
            name=node_name,
            volumes=["/var/run/docker.sock:/host/var/run/docker.sock"],
            environment=env,
        )

    def prepare_chaincode_env(self, fabric_version: str) -> None:
        self.client.images.pull(
            "hyperledger/fabric-ccenv",
            tag=fabric_version.rsplit(".", 1)[0],
        )
