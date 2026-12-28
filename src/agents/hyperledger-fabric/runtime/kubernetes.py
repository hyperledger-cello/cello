# SPDX-License-Identifier: Apache-2.0

import os
import re
from typing import Any, Dict, List, Optional

from kubernetes import client as k8s_client
from kubernetes import config as k8s_config
from kubernetes.client.exceptions import ApiException

from node.enums import NodeType
from runtime.base import NodeNotFoundError, RuntimeBackend

_PHASE_TO_STATUS = {
    "Running": "running",
    "Pending": "created",
    "Succeeded": "exited",
    "Failed": "exited",
}


def _to_k8s_name(node_name: str) -> str:
    """Convert a Fabric node FQDN (e.g. peer0.org1.example.com) to a DNS-1123 label."""
    sanitized = re.sub(r"[^a-z0-9-]+", "-", node_name.lower()).strip("-")
    return sanitized[:63].rstrip("-")


def _decode_env_value(value: Any) -> str:
    if isinstance(value, bytes):
        return value.decode("utf-8")
    return str(value)


class KubernetesRuntime(RuntimeBackend):
    """Kubernetes-based orchestration backend for Hyperledger Fabric nodes."""

    def __init__(
        self,
        core_v1: Optional[k8s_client.CoreV1Api] = None,
        apps_v1: Optional[k8s_client.AppsV1Api] = None,
        namespace: Optional[str] = None,
    ) -> None:
        self._core_v1 = core_v1
        self._apps_v1 = apps_v1
        self._namespace = namespace or os.environ.get("CELLO_K8S_NAMESPACE", "default")
        self._config_loaded = core_v1 is not None and apps_v1 is not None

    def _ensure_config(self) -> None:
        if self._config_loaded:
            return
        try:
            k8s_config.load_incluster_config()
        except k8s_config.ConfigException:
            k8s_config.load_kube_config()
        self._config_loaded = True

    @property
    def core_v1(self) -> k8s_client.CoreV1Api:
        if self._core_v1 is None:
            self._ensure_config()
            self._core_v1 = k8s_client.CoreV1Api()
        return self._core_v1

    @property
    def apps_v1(self) -> k8s_client.AppsV1Api:
        if self._apps_v1 is None:
            self._ensure_config()
            self._apps_v1 = k8s_client.AppsV1Api()
        return self._apps_v1

    def _get_node_pod(self, node_name: str):
        k8s_name = _to_k8s_name(node_name)
        try:
            pods = self.core_v1.list_namespaced_pod(
                namespace=self._namespace,
                label_selector=f"cello.hyperledger.org/node={k8s_name}",
            )
        except ApiException as exc:
            if exc.status == 404:
                raise NodeNotFoundError(f"Node {node_name} not found") from exc
            raise

        if not pods.items:
            raise NodeNotFoundError(f"Node {node_name} not found")
        return pods.items[0]

    def get_node_status(self, node_name: str) -> str:
        pod = self._get_node_pod(node_name)
        phase = getattr(pod.status, "phase", None) or "Unknown"
        return _PHASE_TO_STATUS.get(phase, phase.lower())

    def get_node_logs(self, node_name: str, tail: int = 200) -> str:
        pod = self._get_node_pod(node_name)
        try:
            logs = self.core_v1.read_namespaced_pod_log(
                name=pod.metadata.name,
                namespace=self._namespace,
                tail_lines=tail,
                timestamps=False,
            )
        except ApiException as exc:
            if exc.status == 404:
                raise NodeNotFoundError(f"Node {node_name} not found") from exc
            raise
        if isinstance(logs, bytes):
            return logs.decode("utf-8", errors="replace")
        return str(logs)

    def _service_ports(self, node_type: NodeType) -> List[k8s_client.V1ServicePort]:
        if node_type == NodeType.PEER:
            return [
                k8s_client.V1ServicePort(name="listen", port=7051, target_port=7051),
                k8s_client.V1ServicePort(name="chaincode", port=7052, target_port=7052),
                k8s_client.V1ServicePort(name="operations", port=9444, target_port=9444),
            ]
        return [
            k8s_client.V1ServicePort(name="listen", port=7050, target_port=7050),
            k8s_client.V1ServicePort(name="admin", port=7053, target_port=7053),
            k8s_client.V1ServicePort(name="operations", port=9443, target_port=9443),
        ]

    def create_node(
        self,
        node_type: NodeType,
        node_name: str,
        image: str,
        command: str,
        environment: Dict[str, Any],
    ) -> None:
        k8s_name = _to_k8s_name(node_name)
        labels = {
            "app.kubernetes.io/managed-by": "cello",
            "cello.hyperledger.org/node": k8s_name,
            "cello.hyperledger.org/node-type": node_type.name.lower(),
        }
        env_vars = [
            k8s_client.V1EnvVar(name=k, value=_decode_env_value(v))
            for k, v in environment.items()
        ]
        ports = self._service_ports(node_type)
        container_ports = [
            k8s_client.V1ContainerPort(name=p.name, container_port=p.port)
            for p in ports
        ]

        deployment = k8s_client.V1Deployment(
            metadata=k8s_client.V1ObjectMeta(name=k8s_name, labels=labels),
            spec=k8s_client.V1DeploymentSpec(
                replicas=1,
                selector=k8s_client.V1LabelSelector(match_labels={"cello.hyperledger.org/node": k8s_name}),
                template=k8s_client.V1PodTemplateSpec(
                    metadata=k8s_client.V1ObjectMeta(labels=labels),
                    spec=k8s_client.V1PodSpec(
                        containers=[
                            k8s_client.V1Container(
                                name="fabric-node",
                                image=image,
                                command=["sh", "-c", command],
                                env=env_vars,
                                ports=container_ports,
                            )
                        ]
                    ),
                ),
            ),
        )

        service = k8s_client.V1Service(
            metadata=k8s_client.V1ObjectMeta(name=k8s_name, labels=labels),
            spec=k8s_client.V1ServiceSpec(
                type="ClusterIP",
                selector={"cello.hyperledger.org/node": k8s_name},
                ports=ports,
            ),
        )

        self.apps_v1.create_namespaced_deployment(namespace=self._namespace, body=deployment)
        self.core_v1.create_namespaced_service(namespace=self._namespace, body=service)
