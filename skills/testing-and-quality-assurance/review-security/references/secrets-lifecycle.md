# Secrets and encryption

Trace each credential, certificate or encryption key by identifier and version only. Use synthetic
markers to reason about disclosure. Omit values, tokens, raw plans and state from review output.

- Identify the issuer, owner, permitted readers and delivery path to the workload. Follow copies
  through environment variables, logs, build artifacts, caches and backups. Check reader scope,
  retention and deletion for each copy. Configuration visibility alone cannot establish access
  to a secret value.
- For Terraform, inspect how values flow into attributes, outputs and saved artifacts. The
  [sensitive flag](https://developer.hashicorp.com/terraform/language/manage-sensitive-data)
  masks ordinary display while values can persist in plans and state. Check backend and artifact
  permissions, encryption and historical versions using sanitized metadata.
- Verify transport protection on each hop and encryption at rest for primary data, replicas and
  snapshots. Identify the required key owner, key selection and who can use, administer, export,
  disable or delete the key. Encryption alone leaves authorized plaintext readers in scope.
- For Azure Key Vault, identify the active authorization model. Check vault management, secret
  retrieval and cryptographic operations separately. For a service using a customer-managed key,
  trace its managed identity to the required key operations and version.
- Check issuance and expiry monitoring, rotation overlap, consumer reload and evidence of adoption
  before retiring a version. Verify whether older ciphertext or backups still require the old key.
  Flag stale pins, cached credentials and unrevoked copies. For suspected compromise, identify
  urgent revocation needs and affected consumers. Record recovery ownership
  and retention constraints before recommending irreversible retirement. Leave rotation, revocation
  and recovery operations outside review.
