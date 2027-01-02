import base64
import logging
import os
import subprocess
import zipfile
from io import BytesIO

import yaml

from hyperledger_fabric.settings import CRYPTO_CONFIG, FABRIC_TOOL, CELLO_HOME, FABRIC_VERSION
from node.enums import NodeType
from runtime import get_runtime

LOG = logging.getLogger(__name__)


def get_node_status(node_type: str, name: str) -> str:
    with open(
        CRYPTO_CONFIG,
        "r",
        encoding="utf-8",
    ) as f:
        crypto_config = yaml.safe_load(f)
    domain = crypto_config["PeerOrgs" if node_type == NodeType.PEER.name else "OrdererOrgs"][0]["Domain"]
    return get_runtime().get_node_status(f"{name}.{domain}")


def get_node_logs(node_type: str, name: str, tail: int = 200) -> str:
    with open(CRYPTO_CONFIG, "r", encoding="utf-8") as f:
        crypto_config = yaml.safe_load(f)
    domain = crypto_config["PeerOrgs" if node_type == NodeType.PEER.name else "OrdererOrgs"][0]["Domain"]
    return get_runtime().get_node_logs(f"{name}.{domain}", tail=tail)


def create_node(node_type: str, name: str) -> bytes:
    return _create_node(NodeType.PEER if node_type == NodeType.PEER.name else NodeType.ORDERER, name)


def _create_node(node_type: NodeType, name: str) -> bytes:
    # edit CRYPTO_CONFIG
    edited = False
    with open(
        CRYPTO_CONFIG,
        "r",
        encoding="utf-8",
    ) as f:
        crypto_config = yaml.safe_load(f)
        organization = crypto_config["PeerOrgs" if node_type == NodeType.PEER else "OrdererOrgs"][0]
        specs = organization["Specs"]
        if name not in [spec["Hostname"] for spec in specs]:
            specs.append(dict(Hostname=name))
            edited = True

    if edited:
        with open(
            CRYPTO_CONFIG,
            "w",
            encoding="utf-8",
        ) as f:
            yaml.safe_dump(crypto_config, f)

    command = [
        os.path.join(FABRIC_TOOL, "cryptogen"),
        "extend",
        "--input={}".format(CELLO_HOME),
        "--config={}".format(CRYPTO_CONFIG),
    ]
    LOG.info(" ".join(command))
    LOG.info(subprocess.run(
        command,
        check=True,
        text=True,
        capture_output=True,
    ).stdout)

    with open(
            os.path.join(
                CELLO_HOME,
                "config",
                "core.yaml" if node_type == NodeType.PEER else "orderer.yaml"),
            "r") as f:
        cfg = yaml.safe_load(f)

    runtime = get_runtime()
    domain = name + "." + organization["Domain"]
    if node_type == NodeType.PEER:
        cfg_updates = {
            "peer_tls_enabled": True,
            "operations_listenAddress": "0.0.0.0:9444",
            "peer_gossip_externalEndpoint": domain + ":7051",
            "peer_id": domain,
            "peer_localMspId": organization["Domain"].split(".", 1)[0].capitalize() + "MSP",
            "peer_mspConfigPath": "/etc/hyperledger/fabric/msp",
            "peer_tls_cert_file": "/etc/hyperledger/fabric/tls/server.crt",
            "peer_tls_key_file": "/etc/hyperledger/fabric/tls/server.key",
            "peer_tls_rootcert_file": "/etc/hyperledger/fabric/tls/ca.crt",
            **runtime.peer_config_overrides(),
        }
    else:
        cfg_updates = {
            "Admin_TLS_Enabled": True,
            "Admin_ListenAddress": "0.0.0.0:7053",
            "Admin_TLS_Certificate": "/etc/hyperledger/fabric/tls/server.crt",
            "Admin_TLS_PrivateKey": "/etc/hyperledger/fabric/tls/server.key",
            "ChannelParticipation_Enabled": True,
            "General_Cluster_ClientCertificate": "/etc/hyperledger/fabric/tls/server.crt",
            "General_Cluster_ClientPrivateKey": "/etc/hyperledger/fabric/tls/server.key",
            "General_ListenAddress": "0.0.0.0",
            "General_ListenPort": 7050,
            "General_LocalMSPID": "OrdererMSP",
            "General_LocalMSPDir": "/etc/hyperledger/fabric/msp",
            "General_TLS_Enabled": True,
            "General_TLS_Certificate": "/etc/hyperledger/fabric/tls/server.crt",
            "General_TLS_PrivateKey": "/etc/hyperledger/fabric/tls/server.key",
            "General_TLS_RootCAs": "[/etc/hyperledger/fabric/tls/ca.crt]",
            "General_BootstrapMethod": "none",
            "Metrics_Provider": "prometheus",
            "Operations_ListenAddress": "0.0.0.0:9443",
        }

    for key, value in cfg_updates.items():
        sub_keys = key.split("_")
        cfg_iterator = cfg
        for sub_key in sub_keys[:-1]:
            cfg_iterator = cfg_iterator.setdefault(sub_key, {})
        cfg_iterator[sub_keys[-1]] = value

    node_directory = os.path.join(
        CELLO_HOME,
        "peerOrganizations" if node_type == NodeType.PEER else "ordererOrganizations",
        organization["Domain"],
        "peers" if node_type == NodeType.PEER else "orderers",
        domain
    )

    msp_buffer = BytesIO()
    with zipfile.ZipFile(msp_buffer, 'w') as z:
        folder_path = os.path.join(node_directory, "msp")
        LOG.info("Compress MSP in " + folder_path)
        for root, dirs, files in os.walk(folder_path):
            for file in files:
                full_path = os.path.join(root, file)
                rel_path = os.path.relpath(full_path, os.path.dirname(folder_path))
                LOG.info("Compress " + full_path + " into " + rel_path)
                z.write(full_path, rel_path)

    tls_buffer = BytesIO()
    with zipfile.ZipFile(tls_buffer, 'w') as z:
        folder_path = os.path.join(node_directory, "tls")
        LOG.info("Compress TLS in " + folder_path)
        for root, dirs, files in os.walk(folder_path):
            for file in files:
                full_path = os.path.join(root, file)
                rel_path = os.path.relpath(full_path, os.path.dirname(folder_path))
                LOG.info("Compress " + full_path + " into " + rel_path)
                z.write(full_path, rel_path)

    cfg_file_name = "core.yaml" if node_type == NodeType.PEER else "orderer.yaml"
    with open(
        os.path.join(
            node_directory,
            cfg_file_name),
        "w",
        encoding="utf-8",
    ) as f:
        yaml.safe_dump(cfg, f)

    cfg_buffer = BytesIO()
    with zipfile.ZipFile(cfg_buffer, "w") as z:
        z.writestr(cfg_file_name, yaml.safe_dump(cfg))

    tls = base64.b64encode(tls_buffer.getvalue())
    cfg_b64 = base64.b64encode(cfg_buffer.getvalue())
    environment = {
        "HLF_NODE_MSP": base64.b64encode(msp_buffer.getvalue()),
        "HLF_NODE_TLS": tls,
        "HLF_NODE_PEER_CONFIG": cfg_b64,
        "HLF_NODE_ORDERER_CONFIG": cfg_b64,
        "platform": "linux/amd64",
        "FABRIC_LOGGING_SPEC": "INFO",
        "CORE_PEER_TLS_ENABLED": "true",
        "CORE_PEER_PROFILE_ENABLED": "false",
        "CORE_PEER_TLS_CERT_FILE": "/etc/hyperledger/fabric/tls/server.crt",
        "CORE_PEER_TLS_KEY_FILE": "/etc/hyperledger/fabric/tls/server.key",
        "CORE_PEER_TLS_ROOTCERT_FILE": "/etc/hyperledger/fabric/tls/ca.crt",
        "CORE_PEER_ID": domain,
        "CORE_PEER_ADDRESS": domain + ":7051",
        "CORE_PEER_LISTENADDRESS": "0.0.0.0:7051",
        "CORE_PEER_CHAINCODEADDRESS": domain + ":7052",
        "CORE_PEER_CHAINCODELISTENADDRESS": "0.0.0.0:7052",
        "CORE_PEER_GOSSIP_BOOTSTRAP": domain + ":7051",
        "CORE_PEER_GOSSIP_EXTERNALENDPOINT": domain + ":7051",
        "CORE_PEER_LOCALMSPID": organization["Domain"].split(".", 1)[0].capitalize() + "MSP",
        "CORE_PEER_MSPCONFIGPATH": "/etc/hyperledger/fabric/msp",
        "CORE_OPERATIONS_LISTENADDRESS": "0.0.0.0:9444",
        "CORE_METRICS_PROVIDER": "prometheus",
    } if node_type == NodeType.PEER else {
        "HLF_NODE_MSP": base64.b64encode(msp_buffer.getvalue()),
        "HLF_NODE_TLS": base64.b64encode(tls_buffer.getvalue()),
        "HLF_NODE_PEER_CONFIG": cfg_b64,
        "HLF_NODE_ORDERER_CONFIG": cfg_b64,
        "platform": "linux/amd64",
        "FABRIC_LOGGING_SPEC": "INFO",
        "ORDERER_GENERAL_LISTENADDRESS": "0.0.0.0",
        "ORDERER_GENERAL_LISTENPORT": "7050",
        "ORDERER_GENERAL_LOCALMSPID": "OrdererMSP",
        "ORDERER_GENERAL_LOCALMSPDIR": "/etc/hyperledger/fabric/msp",
        "ORDERER_GENERAL_TLS_ENABLED": "true",
        "ORDERER_GENERAL_TLS_PRIVATEKEY": "/etc/hyperledger/fabric/tls/server.key",
        "ORDERER_GENERAL_TLS_CERTIFICATE": "/etc/hyperledger/fabric/tls/server.crt",
        "ORDERER_GENERAL_TLS_ROOTCAS": "[/etc/hyperledger/fabric/tls/ca.crt]",
        "ORDERER_GENERAL_CLUSTER_CLIENTCERTIFICATE": "/etc/hyperledger/fabric/tls/server.crt",
        "ORDERER_GENERAL_CLUSTER_CLIENTPRIVATEKEY": "/etc/hyperledger/fabric/tls/server.key",
        "ORDERER_GENERAL_CLUSTER_ROOTCAS": "[/etc/hyperledger/fabric/tls/ca.crt]",
        "ORDERER_GENERAL_BOOTSTRAPMETHOD": "none",
        "ORDERER_CHANNELPARTICIPATION_ENABLED": "true",
        "ORDERER_ADMIN_TLS_ENABLED": "true",
        "ORDERER_ADMIN_TLS_CERTIFICATE": "/etc/hyperledger/fabric/tls/server.crt",
        "ORDERER_ADMIN_TLS_PRIVATEKEY": "/etc/hyperledger/fabric/tls/server.key",
        "ORDERER_ADMIN_TLS_ROOTCAS": "[/etc/hyperledger/fabric/tls/ca.crt]",
        "ORDERER_ADMIN_TLS_CLIENTROOTCAS": "[/etc/hyperledger/fabric/tls/ca.crt]",
        "ORDERER_ADMIN_LISTENADDRESS": "0.0.0.0:7053",
        "ORDERER_OPERATIONS_LISTENADDRESS": "0.0.0.0:9443",
        "ORDERER_METRICS_PROVIDER": "prometheus",
    }

    runtime.create_node(
        node_type=node_type,
        node_name=domain,
        image="hyperledger/fabric:" + FABRIC_VERSION,
        command="bash /tmp/init.sh " + ('"peer node start"' if node_type == NodeType.PEER else '"orderer"'),
        environment=environment,
    )
    return tls
