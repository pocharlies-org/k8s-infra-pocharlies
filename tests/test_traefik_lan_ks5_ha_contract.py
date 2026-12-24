from pathlib import Path
import unittest

import yaml


ROOT = Path(__file__).resolve().parents[1]


class TraefikLanKs5HaContractTest(unittest.TestCase):
    def setUp(self) -> None:
        self.values_text = (ROOT / "networking/traefik-lan/values.yaml").read_text(
            encoding="utf-8"
        )
        self.values = yaml.safe_load(self.values_text)
        documents = list(
            yaml.safe_load_all(
                (ROOT / "networking/dns/coredns-custom.yaml").read_text(
                    encoding="utf-8"
                )
            )
        )
        self.coredns = documents[0]
        metallb_documents = list(
            yaml.safe_load_all(
                (ROOT / "networking/metallb/ippool.yaml").read_text(
                    encoding="utf-8"
                )
            )
        )
        self.l2 = {
            document["metadata"]["name"]: document["spec"]
            for document in metallb_documents
            if document["kind"] == "L2Advertisement"
        }
        self.pools = {
            document["metadata"]["name"]: document["spec"]
            for document in metallb_documents
            if document["kind"] == "IPAddressPool"
        }

    def test_traefik_lan_runs_on_the_ups_node_and_the_tailscale_router(self) -> None:
        # INFRA-2007: externalTrafficPolicy Local drops the VIP on a node without a
        # local pod, and ubuntu is the Tailscale subnet router.
        self.assertEqual(self.values["deployment"]["replicas"], 2)
        self.assertNotIn("nodeSelector", self.values)
        self.assertEqual(
            self.values["priorityClassName"], "system-node-critical"
        )
        self.assertEqual(
            self.values["podDisruptionBudget"],
            {"enabled": False},
        )
        self.assertEqual(
            self.values["service"]["spec"]["externalTrafficPolicy"], "Local"
        )
        self.assertEqual(
            self.values["tolerations"],
            [
                {
                    "key": "dedicated",
                    "operator": "Equal",
                    "value": "llm",
                    "effect": "NoSchedule",
                },
                {
                    "key": "node.kubernetes.io/disk-pressure",
                    "operator": "Exists",
                    "effect": "NoSchedule",
                },
                {
                    "key": "node.kubernetes.io/memory-pressure",
                    "operator": "Exists",
                    "effect": "NoSchedule",
                },
            ],
        )
        self.assertEqual(
            self.values["affinity"],
            {
                "nodeAffinity": {
                    "requiredDuringSchedulingIgnoredDuringExecution": {
                        "nodeSelectorTerms": [
                            {
                                "matchExpressions": [
                                    {
                                        "key": "kubernetes.io/hostname",
                                        "operator": "In",
                                        "values": ["dgx3", "ubuntu"],
                                    }
                                ]
                            }
                        ]
                    }
                },
                "podAntiAffinity": {
                    "requiredDuringSchedulingIgnoredDuringExecution": [
                        {
                            "topologyKey": "kubernetes.io/hostname",
                            "labelSelector": {
                                "matchLabels": {
                                    "app.kubernetes.io/name": "traefik",
                                    "app.kubernetes.io/instance": "traefik-lan-traefik-lan",
                                }
                            },
                        }
                    ]
                },
            },
        )
        self.assertEqual(self.values["topologySpreadConstraints"], [])

    def test_lan_vips_are_announced_only_from_physical_lan_nodes(self) -> None:
        host = lambda name: {"matchLabels": {"kubernetes.io/hostname": name}}
        self.assertEqual(self.l2["lan-l2"]["nodeSelectors"], [host("ubuntu")])
        self.assertEqual(self.l2["dns-l2"]["nodeSelectors"], [host("dgx3")])
        self.assertEqual(
            self.l2["traefik-l2"]["nodeSelectors"], [host("dgx3"), host("ubuntu")]
        )
        self.assertEqual(
            self.pools["traefik-pool"]["addresses"], ["192.168.50.240/32"]
        )
        self.assertFalse(self.pools["traefik-pool"]["autoAssign"])
        self.assertNotIn("192.168.50.240/32", self.pools["lan-pool"]["addresses"])

    def test_home_egress_rejects_the_node_network(self) -> None:
        config = yaml.safe_load(
            (ROOT / "platform/casa-egress/squid-config.yaml").read_text(encoding="utf-8")
        )["data"]["squid.conf"]
        self.assertIn("acl red_del_nodo src 10.42.7.0/31", config)
        self.assertLess(
            config.index("http_access deny red_del_nodo"),
            config.index("http_access allow clientes_cluster"),
        )

    def test_home_egress_lives_on_dgx3(self) -> None:
        for path in (
            "platform/casa-egress/deployment.yaml",
        ):
            deploy = next(
                d
                for d in yaml.safe_load_all((ROOT / path).read_text(encoding="utf-8"))
                if d and d["kind"] == "Deployment"
            )
            pod = deploy["spec"]["template"]["spec"]
            self.assertEqual(pod["nodeSelector"], {"kubernetes.io/hostname": "dgx3"})
            self.assertEqual(pod["priorityClassName"], "system-node-critical")
            self.assertIn(
                {
                    "key": "dedicated",
                    "operator": "Equal",
                    "value": "llm",
                    "effect": "NoSchedule",
                },
                pod["tolerations"],
            )

    def test_harbor_lan_resolves_to_the_cluster_service(self) -> None:
        self.assertNotIn("harbor-lan.override", self.coredns["data"])
        server = self.coredns["data"]["edani-public-lan.server"]
        self.assertIn(
            "rewrite name exact harbor.lan.e-dani.com "
            "traefik-lan.traefik-lan.svc.cluster.local",
            server,
        )
        self.assertIn("kubernetes cluster.local in-addr.arpa ip6.arpa", server)
        # The IP itself is legitimate for the hosts pins added by INFRA-588
        # (dgx/s3.e-dani.com); what must not happen is harbor going through
        # one of those instead of the rewrite above.
        self.assertNotIn("192.168.50.240 harbor", server)

    def test_libreplay_lan_synthetic_resolves_to_the_cluster_service(self) -> None:
        # INFRA-889: the in-cluster synthetic probe was flipping to the public
        # Cloudflare edge (521s, incident LPLY-15053); it must resolve to
        # traefik-lan like harbor, litellm and argocd do.
        server = self.coredns["data"]["edani-public-lan.server"]
        self.assertIn(
            "rewrite name exact libreplay.e-dani.com "
            "traefik-lan.traefik-lan.svc.cluster.local",
            server,
        )


if __name__ == "__main__":
    unittest.main()
