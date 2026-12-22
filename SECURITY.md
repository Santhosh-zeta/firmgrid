# Security policy

FirmGrid runs other people's firmware on volunteers' hardware, so security
reports matter a great deal to us.

## Reporting

Please report vulnerabilities privately through
[GitHub security advisories](https://github.com/Santhosh-zeta/firmgrid/security/advisories/new),
not in a public issue. Include what you found, how to reproduce it, and its impact.

You can expect a first answer within 7 days. We will tell you when a fix ships and
credit you in the release notes unless you prefer otherwise.

## Scope

Most valuable: any way for a job to run code on a node, read another project's
jobs or artifacts, forge results, or reach a volunteer's network. The design is in
[docs/SECURITY-MODEL.md](docs/SECURITY-MODEL.md).

## Supported versions

Only the latest release gets security fixes while FirmGrid is below 1.0.
