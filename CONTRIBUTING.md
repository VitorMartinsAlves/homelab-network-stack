# Contributing

Thank you for considering a contribution to Homelab Network Stack.

## Getting started

1. Fork the repository and create a descriptive branch.
2. Make a focused change with documentation and tests when appropriate.
3. Run the checks below.
4. Open a pull request explaining the problem, solution, and validation results.

```bash
python3 -m unittest discover -s tests -v
docker compose config --quiet
```

The Compose check requires a locally configured .env. Test deployments on an isolated Linux host or VM before changing a real network's DNS settings.

## Bug reports

Include the operating system, Docker and Compose versions, image versions, relevant command output, and reproduction steps. Remove credentials, access tokens, private keys, real hostnames and other sensitive information from logs. Never attach your .env file.

## Project principles

Keep the setup simple, preserve existing user data, avoid unnecessary dependencies, and document manual networking steps. Do not introduce breaking defaults or silently modify DHCP, firewall or system DNS settings.

By submitting a contribution, you agree to license your original contribution under the project's MIT license.
