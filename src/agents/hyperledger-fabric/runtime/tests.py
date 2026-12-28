# SPDX-License-Identifier: Apache-2.0

import os
from unittest.mock import MagicMock, patch

import docker
import pytest

from node.enums import NodeType
from runtime import NodeNotFoundError, get_runtime, reset_runtime
from runtime.docker import DockerRuntime


class TestDockerRuntime:
    def test_get_node_status(self):
        mock_client = MagicMock()
        mock_client.containers.get.return_value.status = "running"
        rt = DockerRuntime(client=mock_client)

        assert rt.get_node_status("peer0.org1.example.com") == "running"
        mock_client.containers.get.assert_called_once_with("peer0.org1.example.com")

    def test_get_node_status_not_found_raises_node_not_found(self):
        mock_client = MagicMock()
        mock_client.containers.get.side_effect = docker.errors.NotFound("missing")
        rt = DockerRuntime(client=mock_client)

        with pytest.raises(NodeNotFoundError, match="missing"):
            rt.get_node_status("peer0.org1.example.com")

    def test_get_node_logs_decodes_bytes(self):
        mock_client = MagicMock()
        mock_container = MagicMock()
        mock_container.logs.return_value = b"line1\nline2\n"
        mock_client.containers.get.return_value = mock_container
        rt = DockerRuntime(client=mock_client)

        assert rt.get_node_logs("peer0.org1.example.com", tail=10) == "line1\nline2\n"
        mock_container.logs.assert_called_once_with(tail=10, timestamps=False)

    def test_get_node_logs_not_found_raises_node_not_found(self):
        mock_client = MagicMock()
        mock_client.containers.get.side_effect = docker.errors.NotFound("missing")
        rt = DockerRuntime(client=mock_client)

        with pytest.raises(NodeNotFoundError):
            rt.get_node_logs("peer0.org1.example.com")

    def test_create_node_peer_sets_docker_vm_env(self):
        mock_client = MagicMock()
        rt = DockerRuntime(client=mock_client)

        rt.create_node(
            node_type=NodeType.PEER,
            node_name="peer0.org1.example.com",
            image="hyperledger/fabric:2.5.10",
            command='bash /tmp/init.sh "peer node start"',
            environment={"FABRIC_LOGGING_SPEC": "INFO"},
        )

        _, kwargs = mock_client.containers.run.call_args
        assert kwargs["name"] == "peer0.org1.example.com"
        assert kwargs["network"] == "cello-net"
        assert kwargs["environment"]["CORE_VM_ENDPOINT"] == "unix:///host/var/run/docker.sock"
        assert kwargs["environment"]["CORE_VM_DOCKER_HOSTCONFIG_NETWORKMODE"] == "cello-net"

    def test_prepare_chaincode_env_pulls_ccenv(self):
        mock_client = MagicMock()
        rt = DockerRuntime(client=mock_client)

        rt.prepare_chaincode_env("2.5.10")
        mock_client.images.pull.assert_called_once_with("hyperledger/fabric-ccenv", tag="2.5")


class TestRuntimeFactory:
    def teardown_method(self):
        reset_runtime()

    def test_default_runtime_is_docker(self):
        with patch.dict(os.environ, {}, clear=False):
            os.environ.pop("CELLO_RUNTIME", None)
            rt = get_runtime()
            assert isinstance(rt, DockerRuntime)

    def test_unsupported_runtime_raises_value_error(self):
        with pytest.raises(ValueError, match="Unsupported runtime backend"):
            get_runtime("unknown-backend")


class TestKubernetesRuntime:
    def test_get_node_status_maps_running_phase(self):
        from runtime.kubernetes import KubernetesRuntime

        mock_core = MagicMock()
        mock_pod = MagicMock()
        mock_pod.status.phase = "Running"
        mock_core.list_namespaced_pod.return_value.items = [mock_pod]

        rt = KubernetesRuntime(core_v1=mock_core, apps_v1=MagicMock(), namespace="cello")
        assert rt.get_node_status("peer0.org1.example.com") == "running"
        mock_core.list_namespaced_pod.assert_called_once_with(
            namespace="cello",
            label_selector="cello.hyperledger.org/node=peer0-org1-example-com",
        )

    def test_get_node_status_not_found_when_no_pods(self):
        from runtime.kubernetes import KubernetesRuntime

        mock_core = MagicMock()
        mock_core.list_namespaced_pod.return_value.items = []

        rt = KubernetesRuntime(core_v1=mock_core, apps_v1=MagicMock())
        with pytest.raises(NodeNotFoundError):
            rt.get_node_status("peer0.org1.example.com")

    def test_get_node_logs_returns_pod_log(self):
        from runtime.kubernetes import KubernetesRuntime

        mock_core = MagicMock()
        mock_pod = MagicMock()
        mock_pod.metadata.name = "peer0-org1-example-com-abc12"
        mock_core.list_namespaced_pod.return_value.items = [mock_pod]
        mock_core.read_namespaced_pod_log.return_value = "peer started\n"

        rt = KubernetesRuntime(core_v1=mock_core, apps_v1=MagicMock(), namespace="cello")
        assert rt.get_node_logs("peer0.org1.example.com", tail=50) == "peer started\n"
        mock_core.read_namespaced_pod_log.assert_called_once_with(
            name="peer0-org1-example-com-abc12",
            namespace="cello",
            tail_lines=50,
            timestamps=False,
        )

    def test_create_node_creates_deployment_and_service(self):
        from runtime.kubernetes import KubernetesRuntime

        mock_core = MagicMock()
        mock_apps = MagicMock()
        rt = KubernetesRuntime(core_v1=mock_core, apps_v1=mock_apps, namespace="cello")

        rt.create_node(
            node_type=NodeType.PEER,
            node_name="peer0.org1.example.com",
            image="hyperledger/fabric:2.5.10",
            command='bash /tmp/init.sh "peer node start"',
            environment={"HLF_NODE_TLS": b"base64bytes", "FABRIC_LOGGING_SPEC": "INFO"},
        )

        mock_apps.create_namespaced_deployment.assert_called_once()
        dep_kwargs = mock_apps.create_namespaced_deployment.call_args.kwargs
        assert dep_kwargs["namespace"] == "cello"
        dep = dep_kwargs["body"]
        assert dep.metadata.name == "peer0-org1-example-com"
        env_map = {e.name: e.value for e in dep.spec.template.spec.containers[0].env}
        assert env_map["HLF_NODE_TLS"] == "base64bytes"
        assert env_map["FABRIC_LOGGING_SPEC"] == "INFO"

        mock_core.create_namespaced_service.assert_called_once()
        svc = mock_core.create_namespaced_service.call_args.kwargs["body"]
        assert svc.metadata.name == "peer0-org1-example-com"
        assert [p.port for p in svc.spec.ports] == [7051, 7052, 9444]

    def test_factory_selects_kubernetes_runtime(self):
        from runtime.kubernetes import KubernetesRuntime

        reset_runtime()
        try:
            assert isinstance(get_runtime("kubernetes"), KubernetesRuntime)
            assert isinstance(get_runtime("k8s"), KubernetesRuntime)
        finally:
            reset_runtime()
