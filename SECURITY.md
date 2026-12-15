# Security

## Reporting

Report vulnerabilities or integrity concerns to **info@xcom.dev** (PGP-encrypted preferred).

## Verifying our evaluation claims

Preregistered protocols in this repository are hash-locked (sha16 recorded in a receipt JSON
next to the protocol). Any result published by XCOM carries the protocol hash it was run
against; a run mismatching the lock is graded `UNPREREGISTERED` and is not flagship-eligible.

- Signature verification: **https://xcom.dev/signing-keys.html**
- Fingerprint: `CB5654C4F51314F5A14B7F95E20728559F5F23C6`
- Live verification CI runs on every push to `protocols/**`.

## Scope

This repository contains preregistered evaluation protocols and the benchmark harness. Production
infrastructure, model-routing internals and internal tooling are not part of any public
repository — reports concerning those are accepted at the same address.
