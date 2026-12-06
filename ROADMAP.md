# Roadmap and release acceptance checklist

This is the public, living engineering backlog for Homelab Network Stack. Priorities are ordered by risk and user value rather than by a promise of dates. Check an item only when its acceptance criteria have been met, with links to the relevant PR and CI runs. A green build is not proof that every feature is production-ready.

## Current baseline

The platform automation changes were merged in [PR #3](https://github.com/VitorMartinsAlves/homelab-network-stack/pull/3). The tested head was `b3dda584f7f65b21330acec817a83e08b6aba169`.

- [x] Core DNS and wildcard zone, UDP/TCP resolution, proxy setup, idempotent proxy-host creation.
- [x] Homepage and Uptime Kuma container startup.
- [x] Beszel hub and Step CA startup.
- [x] Private TLS issuance, trust-chain validation and serving the exact newly issued leaf.
- [x] Authenticated read-only control panel, route export/import preview, image-lock export.
- [x] Basic backup/restore smoke test and secondary DNS Compose validation.
- [x] AMD64/ARM64 integration matrix, Trivy and CodeQL checks at the reviewed PR head.
- [x] Public English documentation, MIT license, contribution guide and static site source.

Evidence: [integration](https://github.com/VitorMartinsAlves/homelab-network-stack/actions/runs/47606274279), [security](https://github.com/VitorMartinsAlves/homelab-network-stack/actions/runs/47606274320), [CodeQL](https://github.com/VitorMartinsAlves/homelab-network-stack/actions/runs/47606274296). These cover the reviewed head, not every subsequent main commit or optional feature. Always recheck current CI.

The backup verification changes were merged in [PR #4](https://github.com/VitorMartinsAlves/homelab-network-stack/pull/4), with [passing integration](https://github.com/VitorMartinsAlves/homelab-network-stack/actions/runs/47606669703), [security](https://github.com/VitorMartinsAlves/homelab-network-stack/actions/runs/47606669677) and [CodeQL](https://github.com/VitorMartinsAlves/homelab-network-stack/actions/runs/47606669608). The tests reject incomplete/tampered manifests and verify preservation of the CA root and HTTPS route during restoration.

The encrypted recovery tests from [PR #5](https://github.com/VitorMartinsAlves/homelab-network-stack/pull/5) are merged, with [passing main integration](https://github.com/VitorMartinsAlves/homelab-network-stack/actions/runs/47607493181), [security](https://github.com/VitorMartinsAlves/homelab-network-stack/actions/runs/47607493243), and [CodeQL](https://github.com/VitorMartinsAlves/homelab-network-stack/actions/runs/47607493249). Remaining backup acceptance work includes interruption, insufficient disk space, and all optional module data.

## P0 — reliable installation, security and recovery

- [ ] Reproducible image versions/digests for both architectures: eliminate rolling default tags, verify manifests and add automated dependency-update proposals. Do not invent versions or digests.
- [ ] Verify encrypted Restic backup, repository check, recovery and restoration of DNS, proxy host, CA, certificate trust and optional module data on a disposable host. Test tampered and incomplete backups, permissions, interruption and insufficient space.
- [ ] Harden restore and updates: validate all required artifacts before mutation, document failure recovery, preserve existing data, test rollbacks with compatible data/schema. Do not silently downgrade databases.
- [ ] Verify first-time installation, repeat installs, upgrades and older .env migration. Check reserved LAN addresses, port conflicts, missing Docker, and module combinations.
- [ ] Audit administrative HTTP, CA secrets, backup exposure, panel authentication, Docker socket risk, and secret redaction. Prefer least privilege; run negative tests and document residual trust assumptions.

## P1 — automation and useful integrations

- [ ] Exercise Kuma monitor creation and idempotence against a real supported Kuma server. Verify the optional dependency and conflict handling; never disable TLS verification to make a monitor work.
- [ ] Exercise Beszel agent pairing and real metrics in disposable CI; preserve operator control over keys and Docker access.
- [ ] Test certificate renewal end-to-end, including an expiring certificate and actual replacement served by Nginx; handle existing CA migration without rotating or deleting CA data.
- [ ] Test opt-in Docker discovery, import/export, collision rejection and disabled modules; no automatic exposure of unlabeled containers.
- [ ] Add tested secondary DNS provisioning and safe cluster/zone-transfer guidance, including failover and recovery. DHCP activation requires an explicit operator-controlled migration; never alter a real network in CI.
- [ ] Test LibreSpeed, SmokePing and Dozzle startup and access restrictions; test backup/timer installation, Restic retention and restoration. Document optional components and their resource/security costs.

## P2 — unified control center

- [ ] Refresh status automatically through a least-privilege host-side mechanism; expose useful health and failure states without mounting the Docker socket.
- [ ] Introduce authenticated, explicitly authorized actions using narrowly scoped commands and structured validation. No arbitrary shell, raw Docker API, untrusted paths or automatic destructive actions. Include audit logs, rate limits, CSRF protection and negative tests.
- [ ] Add safe UI flows for domain creation, module management, certificate management, diagnostics and backup operations. Preview mutations and require explicit operator confirmation for disruptive operations.
- [ ] Complete English, Portuguese and Spanish UI translations, accessibility, responsive layout and browser-level tests.

## P3 — release and discoverability

- [ ] Synchronize README, CLI help, module docs, troubleshooting, public website and changelog with verified behavior. Add real screenshots and examples; never claim unsupported features.
- [ ] Verify GitHub Pages publication and sitemap; document owner-only settings, repository metadata, topics and Search Console setup. Search ranking is not guaranteed.
- [ ] Validate clean deployments on AMD64 and ARM64, upgrade and recovery, security checks, and test coverage for high-risk operations. Record exact commit and CI evidence.
- [ ] Publish an honest release-readiness report, versioned changelog and release/tag when supported by permissions and all release gates pass.

## Definition of done and maintenance policy

For every change, use a focused PR; include reproducible tests and updated documentation. Merge only when applicable CI checks on the current PR head pass, the PR is mergeable and the change has been reviewed. Verify main after each merge. Diagnose real failures rather than disabling checks, weakening security, suppressing errors or deleting working features. Do not bypass protections, force-push or change a real production LAN.

The v1.0.0 release gate is the acceptance checklist above, no known unresolved critical defects, a passing main CI matrix and documented operator-required steps. Mark genuine external blockers explicitly; do not call a feature complete without evidence. Continue maintenance and security updates after release until the maintainer requests otherwise.

Authelia and WireGuard are explicitly out of scope. The stack is modular and LAN-oriented; no public exposure, remote VPN or central authentication service is required.
