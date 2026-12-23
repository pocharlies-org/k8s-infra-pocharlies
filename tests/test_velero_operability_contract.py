import json
import re
import textwrap
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
VALUES = (ROOT / "platform/velero/values.yaml").read_text()
NODE_AGENT_CONFIG = (ROOT / "platform/velero/node-agent-config.yaml").read_text()
KUSTOMIZATION = (ROOT / "kustomization.yaml").read_text()
SCHEDULES = (ROOT / "platform/velero/schedules.yaml").read_text()
VOLUME_POLICY = (ROOT / "platform/velero/volume-policy.yaml").read_text()


class VeleroOperabilityContractTest(unittest.TestCase):
    def test_aws_plugin_matches_velero_118_and_is_digest_pinned(self):
        self.assertIn(
            "docker.io/velero/velero-plugin-for-aws:v1.14.2@sha256:"
            "0751144c1c8e52d52c48717fbd13ad5a3061e612ae4d7ad744a946cd5b139d1a",
            VALUES,
        )
        self.assertNotIn("velero-plugin-for-aws:v1.13", VALUES)

    def test_repository_maintenance_has_supported_frequency_and_all_limits(self):
        self.assertIn("defaultRepoMaintainFrequency: 24h0m0s", VALUES)
        self.assertNotIn("defaultRepoMaintenanceFrequency", VALUES)
        section = VALUES.split("repositoryMaintenanceJob:", 1)[1].split(
            "# Use node-agent", 1
        )[0]
        for expected in (
            'keepLatestMaintenanceJobs: 1',
            'cpuRequest: "100m"',
            'cpuLimit: "1"',
            'memoryRequest: "512Mi"',
            'memoryLimit: "2Gi"',
            "loadAffinity:",
            "- key: node-pool",
            'values: ["ks5-nvme"]',
        ):
            self.assertIn(expected, section)
        self.assertEqual(section.count("loadAffinity:"), 1)
        self.assertNotIn("topology: lan", section)

    def test_node_agent_covers_lan_ovh_and_cloud_but_not_remote(self):
        section = VALUES.split("nodeAgent:", 1)[1].split("# Velero server", 1)[0]
        self.assertIn('values: ["lan", "ovh", "cloud"]', section)
        self.assertNotIn('"remote"', section)
        self.assertIn("value: alpha", section)
        self.assertIsNone(re.search(r"^  nodeSelector:\s*$", section, re.MULTILINE))
        self.assertIn("--node-agent-configmap=velero-node-agent-config", section)
        self.assertIn('cpu: "1"', section)
        self.assertNotIn("privileged:", section)

    def test_node_agent_config_limits_data_movers(self):
        match = re.search(
            r"^  node-agent-config\.json: \|\n(?P<body>(?: {4}.*(?:\n|$))+)",
            NODE_AGENT_CONFIG,
            re.MULTILINE,
        )
        self.assertIsNotNone(match)
        config = json.loads(textwrap.dedent(match.group("body")))
        self.assertEqual(
            config["loadConcurrency"],
            {"globalConfig": 1, "prepareQueueLength": 6},
        )
        self.assertEqual(
            config["podResources"],
            {
                "cpuRequest": "10m",
                "cpuLimit": "1000m",
                "memoryRequest": "128Mi",
                "memoryLimit": "1Gi",
            },
        )

    def test_fsb_policy_skips_ephemerals_and_derived_data(self):
        self.assertIn("name: velero-fsb-volume-policy", VOLUME_POLICY)
        self.assertIn("volumeTypes:\n            - emptyDir", VOLUME_POLICY)
        # 66c8717 added the second skip: CNPG-managed PVCs, which CNPG/barman
        # already backs up with real PITR. The durable volume-type selectors
        # below remain forbidden; the CNPG rule matches by pvcLabels only.
        # INFRA-993 adds four more pvcLabels skips: VictoriaMetrics, Loki and
        # Langfuse carry no backup by decision (Dani, 26-10).
        # INFRA-1222 (Dani, 09-11) suma 14: analítica derivada (aiops), caché
        # (buildkit, trivy, pesos de modelo con etiqueta), el export NFS —que es
        # recursión del contenido que ya se copia PVC a PVC— y el mirror de un
        # bucket. Lo que velero v1.18 rechaza del CM entero, con `field X not found
        # in type resourcepolicies.volumeCondition`: las cuatro claves de abajo.
        # Hay más admitidas (`capacity` existe, probado 10-11), así que una clave
        # nueva se prueba con un Backup CR antes de fiarse de esta lista; un CM
        # inválido tumba las 5 schedules vivas.
        # INFRA-1938 suma 4: los pesos de DeepSeek (dos servidores NFS), los perfiles
        # cifrados de nova, que copia Longhorn, y frigate.
        self.assertEqual(VOLUME_POLICY.count("type: skip"), 24)
        self.assertIn("app.kubernetes.io/managed-by: cloudnative-pg", VOLUME_POLICY)
        for no_backup in ("app.kubernetes.io/name: vmsingle", "app.kubernetes.io/name: loki",
                          "app.kubernetes.io/instance: langfuse", "app: langfuse-events-minio",
                          "app: aiops-qdrant-ks5", "app: aiops-falkordb-ks5", "app: buildkitd",
                          "app: nfs-subdir-external-provisioner",
                          "app.kubernetes.io/name: grafana", "app.kubernetes.io/name: vmsingle-rca",
                          "app.kubernetes.io/name: skirmshop-drive-mirror", "component: trivy",
                          "app: ollaya", "app: bge", "app: stt-turbo", "app: gliner2-extract",
                          "app.kubernetes.io/name: sc80-restore-drill",
                          "app.kubernetes.io/name: drill-restore",
                          'nova/cuenta-google: "si"', "app.kubernetes.io/name: frigate"):
            self.assertIn(no_backup, VOLUME_POLICY)
        for condicion_prohibida in ("pvcName", "usedByPods", "csiDrivers", "pvCFolumeAttributes"):
            self.assertNotIn(
                f"          {condicion_prohibida}:", VOLUME_POLICY.split("policies.yaml: |")[1]
            )
        # lo que sí es dato único no se salta: lo entrenado en el ns llm (comparte
        # etiqueta omnivoice-tts-dgx2 entre el modelo descargable y las voces, así
        # que ninguna de las tres PVCs se salta), y el media de whatsapp, que es
        # chat que no se vuelve a descargar
        # en forma de regla (12 espacios), no de prosa: el comentario explica
        # justamente por qué omnivoice-tts-dgx2 NO puede ir en la lista
        for still_protected in ("app: omnivoice-tts-dgx2", "app: omnivoice-tts-trained",
                                "app: voicelab", "app: whatsapp"):
            self.assertNotIn(f"            {still_protected}\n", VOLUME_POLICY)
        for durable_selector in ("persistentVolumeClaim", "csi:"):
            self.assertNotIn(durable_selector, VOLUME_POLICY)
        # una regla `nfs:` sin servidor barrería todos los PV de origen NFS del clúster
        self.assertEqual(
            re.findall(r"(?m)^          nfs:\n +server: (\S+)$", VOLUME_POLICY),
            ["10.0.0.2", "10.0.4.2"],
        )
        self.assertEqual(len(re.findall(r"(?m)^ +nfs:", VOLUME_POLICY)), 2)

    def test_all_schedules_keep_pvc_fsb_and_reference_policy(self):
        schedule_count = SCHEDULES.count("kind: Schedule")
        self.assertEqual(schedule_count, 3)
        self.assertEqual(SCHEDULES.count("defaultVolumesToFsBackup: true"), schedule_count)
        self.assertEqual(SCHEDULES.count("name: velero-fsb-volume-policy"), schedule_count)
        self.assertNotIn("defaultVolumesToFsBackup: false", SCHEDULES)


    def test_configmap_is_gitops_managed_and_server_stays_on_ks5(self):
        self.assertIn("- platform/velero/node-agent-config.yaml", KUSTOMIZATION)
        self.assertIn("- platform/velero/volume-policy.yaml", KUSTOMIZATION)
        self.assertRegex(VALUES, r"(?m)^nodeSelector:\n  node-pool: ks5-nvme$")
        self.assertNotIn("single LAN-pinned node-agent", SCHEDULES)


if __name__ == "__main__":
    unittest.main()
