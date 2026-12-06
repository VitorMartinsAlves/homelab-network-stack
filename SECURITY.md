# Security policy

## Reporting a vulnerability

Please do not post exploitable vulnerabilities, credentials, or private deployment details in public issues. If GitHub private vulnerability reporting is enabled, use the repository's Security tab to report privately. Otherwise, open a public issue requesting a private reporting channel without including exploit details.

Include the affected version or commit, impact, reproduction steps and any proposed mitigation. Redact secrets and identifying network details.

## Deployment guidance

- Run only on trusted networks and restrict Docker-published ports using appropriate firewall rules.
- Never expose the DNS resolver or administration dashboards directly to the internet.
- Use unique passwords and protect .env, backups and certificate keys.
- Monitor upstream security advisories and update pinned image versions after reviewing release notes.

There is no guaranteed response time or formal security support commitment.
