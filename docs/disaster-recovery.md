# Disaster Recovery

## DNS Rollback

```bash
export CONFIRM_CLOUDFLARE_RESTORE=restore-dns-from-backup
scripts/rollback.sh dns docs/dns-backups/pre-ks5.json
```

`external-dns` uses `upsert-only`; it should not delete records during normal
operation.

## Traefik Rollback

```bash
export CONFIRM_TRAEFIK_ROLLBACK=rollback-traefik-edge-to-sauvage
scripts/rollback.sh traefik
```

Then verify:

```bash
kubectl -n traefik-edge get ds traefik-edge -o wide
curl -fsS --resolve "$DOMAIN:443:$CURRENT_SAUVAGE_PUBLIC_IP" "https://$DOMAIN/"
```

## k3s / etcd

Keep the existing etcd snapshot runbook in `k8s-gitops-pocharlies` as the
authoritative cluster restore flow. Before demoting x86, copy the latest
snapshot to durable storage and verify it is present in OVH Object Storage
(bucket `k3s-etcd-snapshots`).

Rollback options:

- If KS-5 join fails: drain/delete the failed KS-5 node and retry Ansible.
- If quorum is unhealthy before x86 demotion: keep x86 as server and remove the
  broken KS-5 member.
- If quorum breaks after x86 demotion: restore from the latest healthy etcd
  snapshot onto x86 or one KS-5 node, then rejoin the remaining nodes.

## Node Removal

```bash
export CONFIRM_NODE_REMOVE=remove-k8s-node
scripts/rollback.sh remove-node ks5-cp-1
```

For Tailscale:

```bash
export CONFIRM_TAILSCALE_REMOVE=remove-tailscale-node
scripts/rollback.sh tailscale ks5-cp-1
```

This logs the node out via SSH; remove stale devices from the Tailscale admin
console/API afterward if needed.

## 1Password Connect (INFRA-511)

The ExternalSecrets read 1Password through `onepassword-connect`, an in-cluster 1Password Connect whose image is in
Harbor, and Harbor reads its own secrets (`harbor-core-keys`, `harbor-registry-creds`, `harbor-s3-ovh-credentials`…) through
it. On a running cluster nothing breaks (the Secrets exist, the image is cached). On a full rebuild, start without the
Kyverno policy `externalsecret-onepassword-to-connect` (the ExternalSecrets then read the `onepassword` SDK store, which
spends the daily quota: one full read is about the whole day) or preload the Connect images, then recreate the two
out-of-band Secrets (`op-credentials`, `onepassword-connect-token`; copies in the Private vault) and add the policy back.
