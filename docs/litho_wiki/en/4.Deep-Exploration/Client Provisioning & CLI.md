# Client Provisioning & CLI

## 1. Module Overview

The **Client Provisioning & CLI** module is the tool-support domain of the `opendxl-client-python` project. It provides a command-line interface (CLI) that allows security operations engineers to generate the cryptographic artifacts (private keys, Certificate Signing Requests, and signed certificates) and configuration files required for a DXL client to connect securely to the DXL fabric.

The module is implemented across four source files:

| File | Responsibility |
|------|---------------|
| [`dxlclient/_cli/__init__.py`](../../../../dxlclient/_cli/__init__.py) | Top-level argument parser, logging configuration, and the `cli_run` entry point |
| [`dxlclient/_cli/_cli_subcommands.py`](../../../../dxlclient/_cli/_cli_subcommands.py) | Concrete subcommand classes, shared argument-parser builders, and user-prompting helpers |
| [`dxlclient/_cli/_crypto.py`](../../../../dxlclient/_cli/_crypto.py) | Cryptographic utilities: `X509Name`, `CsrAndPrivateKeyGenerator`, key-type/curve constants |
| [`dxlclient/_cli/_management_service.py`](../../../../dxlclient/_cli/_management_service.py) | `ManagementService` for communicating with ePO or OpenDXL servers over HTTPS |

The module supports three provisioning methods: **ePO Server**, **OpenDXL Console**, and **External Certificate Authority** (manual).

---

## 2. Architecture

```mermaid
graph TD
    A["cli_run()"] --> B["_create_argparser()"]
    A --> C["_add_subcommand_argparsers()"]
    C --> D["GenerateCsrAndPrivateKeySubcommand"]
    C --> E["ProvisionDxlClientSubcommand"]
    C --> F["UpdateConfigSubcommand"]
    D --> G["CsrAndPrivateKeyGenerator.generate()"]
    E --> G
    E --> H["ManagementService.invoke_command()"]
    H --> I["ePO Server / OpenDXL Console"]
    G --> J["_crypto.py: X509Name, KEY_TYPES, EC_CURVES"]
    F --> K["DxlClientConfig"]
```

The CLI follows a **subcommand pattern**: a single top-level parser (`dxlclient`) dispatches to one of three subcommands, each encapsulated in its own class. Shared argument groups (crypto options, server connection options, config directory) are composed via `argparse.ArgumentParser` parents.

---

## 3. CLI Entry Point

### 3.1 `cli_run()`

Defined at [`dxlclient/_cli/__init__.py:L94`](../../../../dxlclient/_cli/__init__.py#L94), this is the main routine invoked when the `dxlclient` command is executed.

```python
def cli_run():
    """
    Main routine for running CLI commands
    """
    parser = _create_argparser()
    _add_subcommand_argparsers(parser)

    input_args = sys.argv[1:]
    if not input_args:
        input_args = ["-h"]
    parsed_args = parser.parse_args(input_args)

    verbosity_level = 0 if parsed_args.silent else parsed_args.verbose+1
    logging.basicConfig(level=_get_log_level(verbosity_level),
                        format=_get_log_formatter(verbosity_level))
    try:
        parsed_args.func(parsed_args)
    except Exception as ex:  # pylint: disable=broad-except
        logger.error("Command failed. Message: %s", ex)
        if verbosity_level >= 2:
            raise
        sys.exit(1)
```

**Behavior:**
- If no arguments are supplied, `-h` is injected to display help.
- The verbosity level is computed as `0` when `--silent` is set, otherwise `verbose + 1`.
- Exceptions are logged; if verbosity ≥ 2 the exception is re-raised (for debugging), otherwise the process exits with code `1`.

### 3.2 Top-Level Argument Parser

`_create_argparser()` ([`dxlclient/_cli/__init__.py:L25`](../../../../dxlclient/_cli/__init__.py#L25)) creates the root parser with program name `dxlclient`:

| Flag | Action | Default | Description |
|------|--------|---------|-------------|
| `-s`, `--silent` | `store_true` | `False` | Show only errors (no info/debug messages) |
| `-v`, `--verbose` | `count` | `0` | Increase verbosity; repeatable (`-v`, `-vv`, `-vvv`) |

### 3.3 Subcommand Registration

`_add_subcommand_argparsers(parser)` ([`dxlclient/_cli/__init__.py:L44`](../../../../dxlclient/_cli/__init__.py#L44)) iterates over `_SUBCOMMAND_CLASSES` (defined at `L20–L22`):

```python
_SUBCOMMAND_CLASSES = [GenerateCsrAndPrivateKeySubcommand,
                       ProvisionDxlClientSubcommand,
                       UpdateConfigSubcommand]
```

For each class it:
1. Instantiates the subcommand.
2. Adds a subparser with the subcommand's `name` and `help`.
3. Sets `func` to the subcommand's `execute` method via `set_defaults`.
4. Calls `subcommand.add_parser_args(subcommand_parser)` to register subcommand-specific arguments.

Subcommands are **required** (`subparsers.required = True`).

### 3.4 Logging Configuration

| Verbosity Level | Log Level | Formatter |
|----------------|-----------|-----------|
| 0 (silent) | `logging.ERROR` | `%(levelname)s: %(message)s` |
| 1 (`-v`) | `logging.INFO` | `%(levelname)s: %(message)s` |
| 2 (`-vv`) | `logging.DEBUG` | `%(levelname)s: %(message)s` |
| 3+ (`-vvv`) | `logging.DEBUG` | `%(levelname)s: %(name)s: %(message)s` |

Source: `_get_log_level` (`L65`) and `_get_log_formatter` (`L81`).

---

## 4. Subcommands

### 4.1 `GenerateCsrAndPrivateKeySubcommand`

**Purpose:** Generate a private key and a Certificate Signing Request (CSR) locally, without contacting any remote server. Useful when an external CA will sign the certificate.

**Key operations:**
- Parses crypto arguments (key type, size, curve, subject DN fields).
- Calls `CsrAndPrivateKeyGenerator.generate()` from `_crypto.py`.
- Writes the CSR and private key to files in the specified `CONFIG_DIR`.

**File naming convention** (based on `--file-prefix`, default `client`):
- Certificate: `<prefix>.crt` (via `_cert_filename`, `L337`)
- CSR: `<prefix>.csr` (via `_csr_filename`, `L348`)
- Private key: `<prefix>.key` (via `_private_key_filename`, `L361`)

### 4.2 `ProvisionDxlClientSubcommand`

**Purpose:** Full provisioning workflow — generate key/CSR, submit the CSR to a remote management service (ePO or OpenDXL) for signing, retrieve the signed certificate and CA bundle, and write the complete `dxlclient.config` file.

**Execution flow** (from the business flow research):

| Step | Operation | Code Entry Point |
|------|-----------|-----------------|
| 1 | Parse CLI arguments (output dir, server host, client CN) | `ProvisionDxlClientSubcommand.execute` |
| 2 | Generate private key and CSR | `CsrAndPrivateKeyGenerator.generate` |
| 3 | Send CSR to Management Service for signing | `ManagementService.invoke_command` |
| 4 | Save signed certificate, CA bundle, key, and config to output directory | `ProvisionDxlClientSubcommand.execute` |

**Server connection arguments** (from `_get_server_argparser`, `L250`):

| Flag | Metavar | Default | Description |
|------|---------|---------|-------------|
| `host` (positional) | `HOST_NAME` | — | Hostname of the management service |
| `-u`, `--user` | `USERNAME` | `None` | User registered at the management service |
| `-p`, `--password` | `PASSWORD` | `None` | Password for the management service user |
| `-t`, `--port` | `PORT` | `8443` | Port of the management service |
| `-e`, `--truststore` | `TRUSTSTORE_FILE` | `None` | PEM CA file for validating the server certificate |
| `--insecure` | — | `False` | Disable certificate validation entirely |

**Certificate validation logic** (`_server_verify_from_cli_args`, `L286`):
- If `--insecure` is set: returns `False` (validation disabled). Raises an error if combined with `--truststore`.
- If `--truststore` is set: validates the file exists, returns the file path.
- Otherwise: returns `True` (use system trusted CAs).

### 4.3 `UpdateConfigSubcommand`

**Purpose:** Update an existing `dxlclient.config` file, for example to add new brokers or modify settings, without regenerating certificates.

---

## 5. Shared Argument Parsers

### 5.1 Config Directory (`_get_config_argparser`, `L173`)

| Argument | Metavar | Description |
|----------|---------|-------------|
| `config_dir` (positional) | `CONFIG_DIR` | Path to the config directory |

### 5.2 Crypto Options (`_get_crypto_argparser`, `L187`)

| Flag | Metavar | Default | Description |
|------|---------|---------|-------------|
| `-f`, `--file-prefix` | `PREFIX` | `client` | File prefix for CSR, key, and cert files |
| `-s`, `--san` | `NAME` | `None` | Subject Alternative Name(s) to add to the CSR (nargs=`*`) |
| `-P`, `--passphrase` | `PASS` | `None` | Password for the private key (prompted if not given) |
| `--key-type` | `TYPE` | `rsa` | Private key type: `rsa` or `ec` (choices from `KEY_TYPES`) |
| `--key-bits` | `BITS` | `2048` | RSA key size in bits (choices from `RSA_KEY_SIZES`) |
| `--key-curve` | `CURVE` | `secp256r1` | Named curve for EC keys (choices from `EC_CURVES`) |

**Optional CSR Subject DN arguments** (argument group `"optional csr subject arguments"`):

| Flag | Metavar | Description |
|------|---------|-------------|
| `--country` | `COUNTRY` | Country (C) in the Subject DN |
| `--state-or-province` | `STATE` | State or province (ST) |
| `--locality` | `LOCALITY` | Locality (L) |
| `--organization` | `ORG` | Organization (O) |
| `--organizational-unit` | `ORG_UNIT` | Organizational Unit (OU) |
| `--email-address` | `EMAIL` | e-mail address |

### 5.3 Server Connection (`_get_server_argparser`, `L250`)

See Section 4.2 above.

---

## 6. User Prompting Mechanism

The CLI supports interactive prompting for sensitive or required values that are not supplied on the command line.

### 6.1 `_PromptArg` Class (`L29`)

A simple data class holding:
- `name`: the attribute name on the `argparse.Namespace`
- `title`: the text displayed before the prompt (e.g., `"server username"`)
- `confirm`: whether to require the user to enter the value twice

### 6.2 `_get_value_from_prompt(title, confirm)` (`L79`)

- Uses `getpass.getpass()` so input is not echoed.
- Rejects empty values.
- If `confirm=True`, prompts a second time and requires both values to match.
- Loops until valid input is received.

### 6.3 `_password_action_prompt(title, confirm)` (`L109`)

Returns a factory for a custom `argparse.Action` subclass (`PasswordAction`, `L127`). When the argument value is `None` (i.e., the flag was present on the command line without a value), it triggers the interactive prompt. This is used for `--passphrase` and `--password`.

### 6.4 `_prompt_required_args(input_args, required_args)` (`L138`)

Iterates over a list of `_PromptArg` objects. For each, if the corresponding attribute on `input_args` is falsy, it prompts the user and stores the result.

### 6.5 `_prompt_server_args(args)` (`L157`)

Convenience wrapper that prompts for `user` and `password` if not already set:

```python
_prompt_required_args(args,
                      [_PromptArg("user", "server username", confirm=False),
                       _PromptArg("password", "server password", confirm=False)])
```

---

## 7. Cryptographic Utilities

Imported from `dxlclient._cli._crypto` (`_cli_subcommands.py:L17–L18`):

| Symbol | Purpose |
|--------|---------|
| `X509Name` | Strongly-typed representation of an X.509 subject DN |
| `validate_cert_pem` | Validates that a string is a valid PEM-encoded certificate |
| `CsrAndPrivateKeyGenerator` | Generates a private key and CSR using the specified algorithm |
| `KEY_TYPES` | Allowed key types (e.g., `rsa`, `ec`) |
| `RSA_KEY_SIZES` | Allowed RSA key sizes (e.g., `2048`, `4096`) |
| `EC_CURVES` | Allowed EC named curves (e.g., `secp256r1`, `secp384r1`) |

### 7.1 `get_x509_name_from_cli_args(common_name, args)` (`L316`)

Translates the parsed CLI arguments into an `X509Name` object:

```python
x509_name = X509Name(common_name)
x509_name.country_name = args.country
x509_name.state_or_province_name = args.state_or_province
x509_name.locality_name = args.locality
x509_name.organization_name = args.organization
x509_name.organizational_unit_name = args.organizational_unit
x509_name.email_address = args.email_address
```

### 7.2 `generate_csr_and_private_key(common_name, private_key_filename, args)` (`L373`)

Orchestrates the creation of the `CsrAndPrivateKeyGenerator`, invokes its `generate` method, and writes the resulting CSR and private key to disk.

---

## 8. Management Service Communication

The `ManagementService` class (from `dxlclient._cli._management_service`) handles HTTPS REST communication with the remote provisioning server. It is used by `ProvisionDxlClientSubcommand` to:

1. Submit the CSR for signing.
2. Retrieve the signed certificate.
3. Retrieve the CA bundle.

The server connection parameters (host, port, user, password, truststore/insecure) are derived from the parsed CLI arguments via `_server_verify_from_cli_args`.

---

## 9. Configuration File Artifacts

Upon successful provisioning, the following files are written to the `CONFIG_DIR`:

| File | Content |
|------|---------|
| `dxlclient.config` | JSON configuration file containing broker list, client identity (CN), and paths to PKI files |
| `ca-bundle.crt` | CA certificate bundle for validating broker certificates |
| `<prefix>.crt` | The client's signed certificate |
| `<prefix>.key` | The client's private key |
| `<prefix>.csr` | The Certificate Signing Request (intermediate artifact) |

Constants defined at `_cli_subcommands.py:L24–L25`:
```python
_DXL_CONFIG_FILE_NAME = u"dxlclient.config"
_CA_BUNDLE_FILE_NAME = u"ca-bundle.crt"
```

---

## 10. Object Lifecycle Tracking

The `dxlclient` package (`__init__.py`) provides infrastructure for tracking client object instances:

- **`_ObjectTracker`** (`L24`): A singleton that maintains a thread-safe count (`_obj_count`) of active DXL client objects using an `RLock`. Methods include `obj_constructed` (`L50`), `obj_destructed` (`L63`), `obj_count` (`L77`), and `get_instance` (`L85`).
- **`_BaseObject`** (`L98`): Base class for all client components. Its constructor registers the instance with the tracker (`L105`), and its destructor deregisters it (`L109`).
- **`_NullHandler`** (`L18`): A no-op logging handler attached to the package logger to suppress default logging output.

---

## 11. Sequence Diagram: Provisioning Flow

```mermaid
sequenceDiagram
    participant User
    participant CLI as cli_run()
    participant Sub as ProvisionDxlClientSubcommand
    participant Crypto as CsrAndPrivateKeyGenerator
    participant Mgmt as ManagementService
    participant Server as ePO / OpenDXL

    User->>CLI: dxlclient provisionconfig CONFIG_DIR HOST
    CLI->>Sub: execute(parsed_args)
    Sub->>Crypto: generate(key_type, key_bits, x509_name)
    Crypto-->>Sub: private_key, csr
    Sub->>Mgmt: invoke_command(csr, host, port, user, password)
    Mgmt->>Server: HTTPS POST (CSR)
    Server-->>Mgmt: signed certificate + CA bundle
    Mgmt-->>Sub: certificate, ca_bundle
    Sub->>Sub: write dxlclient.config, .crt, .key, ca-bundle.crt
    Sub-->>User: Provisioning complete
```

---

## 12. Key Design Decisions

1. **Subcommand isolation**: Each provisioning task is a self-contained class, making it straightforward to add new subcommands without modifying existing logic.
2. **Shared argument groups**: Crypto, server, and config arguments are defined once and composed into multiple subcommands via `argparse` parents, ensuring consistency.
3. **Secure password handling**: Passwords are never echoed to stdout; `getpass` is used for all credential prompts.
4. **Flexible certificate validation**: Three modes (system CAs, custom truststore, insecure) accommodate both public and private CA deployments.
5. **Graceful error handling**: At low verbosity, errors are logged and the process exits cleanly; at high verbosity, the full traceback is preserved for debugging.