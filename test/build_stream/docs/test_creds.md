# Credential stores

Build Stream automation keeps transport and product credentials separate.

## OIM transport credential

`test_creds.yml` and `.test_creds.key` are local, gitignored files used only
for password-based SSH to a remote execution OIM. Create them with:

```bash
./setup_env.sh --set-creds
```

For automation, pipe the password through standard input:

```bash
approved-secret-provider | ./setup_env.sh --creds-stdin
```

## GitLab verification token (optional, external GitLab)

`build_stream.yml --tags cleanup` removes the Build Stream credential store, so the cleanup checks
of an external GitLab (`fvt/cleanup/gitlab_external`) can no longer use its `gitlab_api_token`.
They use `gitlab_verify_token` of `test_creds.yml` instead: a personal access token of the
automation user with the **`read_api` scope only** (it reads the group and gets HTTP 404 for the
deleted project; it cannot change anything). The project is addressed by its path from
`build_stream_config.yml`.

```bash
./setup_env.sh --set-gitlab-verify-token                    # hidden prompt
approved-secret-provider | ./setup_env.sh --gitlab-verify-token-stdin
```

In the GitLab pipeline the value comes from the OpenBao secret `test_build_stream`, field
`gitlab_verify_token` (the job `test_cleanup_build_stream` needs the `VAULT_ID_TOKEN` id token).
The secret is read as a mapping of named fields, also when it has only one: the allowed fields are
`oim_password` and `gitlab_verify_token`, each a non-empty single-line string. Any other field, or an
invalid value, stops the job at once; the message names the field and never prints the value.
(Unlike the orchestrator and telemetry secrets, a single field is never taken as the whole file.)
Without the token the three checks are skipped as unverified, never reported as passed.

## Domain credentials

Run the following on the execution OIM. `OMNIA_DATA_PATH`,
`OMNIA_PROJECT_NAME`, and any `<DOMAIN>_DATA_PATH` overrides are read from
`/etc/omnia/omnia.env`; variables that are already exported take precedence.

```bash
./setup_env.sh --set-domain-creds                          # every domain, in order
./setup_env.sh --set-domain-creds --domain orchestrator    # one domain
./setup_env.sh --update-domain-creds [--domain <name>]     # existing stores only
credential-json-provider | ./setup_env.sh --domain-creds-stdin
```

Each domain store and its Vault key are written (0600) to
`<DOMAIN>_DATA_PATH/input/$OMNIA_PROJECT_NAME/` (default
`$OMNIA_DATA_PATH/<domain>/input/$OMNIA_PROJECT_NAME/`):

| Domain | Store / key | Fields |
|--------|-------------|--------|
| `repo_manager` | `repo_manager_config_credentials.yml` / `.repo_manager_config_credentials_key` | `pulp_password`; optional `docker_username`, `docker_password` |
| `image_build_manager` | `image_build_credentials.yml` / `.image_build_credentials_key` | `s3_secret_key`; optional `s3_access_id`, `aarch64_ssh_password` |
| `orchestrator` | `orchestrator_credentials.yml` / `.orchestrator_credentials_key` | `provision_password`, `bmc_username`, `bmc_password`; optional Slurm, OpenLDAP, CSI fields |
| `build_stream` | `build_stream_credentials.yml` / `.build_stream_credentials_key` | `gitlab_root_password`, `gitlab_ssh_password`, `build_stream_auth_username`, `build_stream_auth_password` (8+ characters), `postgres_user`, `postgres_password` |

Behaviour:

- A store counts as configured only when it is Vault-encrypted and every
  required field is a non-empty value. The file existing is not enough.
- `--set-domain-creds` asks before changing a store that is already
  configured. While prompting, pressing Enter keeps the stored value.
- `--update-domain-creds` works only on stores that are already configured.
- `--domain-creds-stdin` takes a JSON object keyed by domain, for example
  `{"repo_manager": {"pulp_password": "..."}, "build_stream": {...}}`. Only
  the domains you list are written, and unknown fields are rejected.
- Only the top-level spec fields are changed. Other data, such as
  BuildStream `oauth_clients` or repo_manager `registry_credentials`, is
  kept.
- For `build_stream`, the Argon2id `build_stream_auth_password_hash` is
  regenerated after every write. The plaintext password is never printed.

The stores are handled by `library/domain_credentials.py`, which
`setup_env.sh` calls. It uses the Ansible Vault API directly because the flat
credential CLI cannot load stores that contain nested data.

BuildStream credentials are shared with the deployed service, and PostgreSQL
keeps its first password in its data volume. After you change BuildStream
credentials, redeploy:

```bash
./omnia.sh -r build_stream
```

If you change the Postgres or GitLab values of a deployment that is already
running, do a full BuildStream cleanup first:

```bash
./omnia.sh -r build_stream --tags cleanup
./setup_env.sh --set-domain-creds --domain build_stream
./omnia.sh -r build_stream
```

Credentials are never generated in datasets or synchronized by the framework.
