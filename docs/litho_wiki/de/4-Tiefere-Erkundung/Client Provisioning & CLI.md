# Client Provisioning & CLI

## 1. Modulübersicht

Das Modul **Client Provisioning & CLI** ist der Bereich für die Werkzeugunterstützung im Projekt `opendxl-client-python`. Es stellt eine Command-Line-Interface (CLI) bereit, mit der Security-Operations-Engineers die kryptografischen Artefakte (Private Keys, Certificate Signing Requests und signierte Zertifikate) sowie die Konfigurationsdateien generieren können, die ein DXL-Client benötigt, um sich sicher mit dem DXL-Fabric zu verbinden.

Das Modul ist in vier Quelldateien implementiert:

| Datei | Verantwortung |
|------|---------------|
| [`dxlclient/_cli/__init__.py`](../../../../dxlclient/_cli/__init__.py) | Top-Level-Argument-Parser, Logging-Konfiguration und der `cli_run`-Einstiegspunkt |
| [`dxlclient/_cli/_cli_subcommands.py`](../../../../dxlclient/_cli/_cli_subcommands.py) | Konkrete Subcommand-Klassen, gemeinsame Argument-Parser-Builder und Hilfsfunktionen für Benutzerabfragen |
| [`dxlclient/_cli/_crypto.py`](../../../../dxlclient/_cli/_crypto.py) | Kryptografische Utilities: `X509Name`, `CsrAndPrivateKeyGenerator`, Konstanten für Schlüsseltypen/Kurven |
| [`dxlclient/_cli/_management_service.py`](../../../../dxlclient/_cli/_management_service.py) | `ManagementService` zur Kommunikation mit ePO- oder OpenDXL-Servern über HTTPS |

Das Modul unterstützt drei Provisionierungsverfahren: **ePO Server**, **OpenDXL Console** und **Externe Certificate Authority** (manuell).

---

## 2. Architektur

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
    H --> I["ePO-Server / OpenDXL-Konsole"]
    G --> J["_crypto.py: X509Name, KEY_TYPES, EC_CURVES"]
    F --> K["DxlClientConfig"]
```

Die CLI folgt einem **Subcommand-Muster**: Ein einzelner Top-Level-Parser (`dxlclient`) leitet an eines von drei Subcommands weiter, wobei jedes in seiner eigenen Klasse kapselt ist. Gemeinsame Argumentgruppen (Krypto-Optionen, Serververbindungsoptionen, Konfigurationsverzeichnis) werden über `argparse.ArgumentParser`-Eltern zusammengeführt.

---

## 3. CLI-Einstiegspunkt

### 3.1 `cli_run()`

Definiert in [`dxlclient/_cli/__init__.py:L94`](../../../../dxlclient/_cli/__init__.py#L94), ist dies die Hauptroutine, die aufgerufen wird, wenn der Befehl `dxlclient` ausgeführt wird.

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

**Verhalten:**
- Wenn keine Argumente übergeben werden, wird `-h` injiziert, um die Hilfe anzuzeigen.
- Das Detailgrad-Level wird als `0` berechnet, wenn `--silent` gesetzt ist, andernfalls als `verbose + 1`.
- Ausnahmen werden protokolliert; wenn der Detailgrad ≥ 2 ist, wird die Ausnahme erneut ausgelöst (zur Fehlersuche), andernfalls beendet sich der Prozess mit dem Code `1`.

### 3.2 Top-Level-Argument-Parser

`_create_argparser()` ([`dxlclient/_cli/__init__.py:L25`](../../../../dxlclient/_cli/__init__.py#L25)) erstellt den Root-Parser mit dem Programmnamen `dxlclient`:

| Flag | Aktion | Standard | Beschreibung |
|------|--------|---------|-------------|
| `-s`, `--silent` | `store_true` | `False` | Zeigt nur Fehler an (keine Info-/Debug-Nachrichten) |
| `-v`, `--verbose` | `count` | `0` | Erhöht den Detailgrad; wiederholbar (`-v`, `-vv`, `-vvv`) |

### 3.3 Registrierung von Unterbefehlen

`_add_subcommand_argparsers(parser)` ([`dxlclient/_cli/__init__.py:L44`](../../../../dxlclient/_cli/__init__.py#L44)) iteriert über `_SUBCOMMAND_CLASSES` (definiert in `L20–L22`):

```python
_SUBCOMMAND_CLASSES = [GenerateCsrAndPrivateKeySubcommand,
                       ProvisionDxlClientSubcommand,
                       UpdateConfigSubcommand]
```

Für jede Klasse führt es folgende Schritte aus:
1. Instanziiert den Subcommand.
2. Fügt einen Subparser mit dem `name` und `help` des Subcommands hinzu.
3. Setzt `func` auf die `execute`-Methode des Subcommands über `set_defaults`.
4. Ruft `subcommand.add_parser_args(subcommand_parser)` auf, um subcommand-spezifische Argumente zu registrieren.

Subcommands sind **verpflichtend** (`subparsers.required = True`).

### 3.4 Logging-Konfiguration

| Verbose-Stufe | Log-Level | Formatter |
|----------------|-----------|-----------|
| 0 (silent) | `logging.ERROR` | `%(levelname)s: %(message)s` |
| 1 (`-v`) | `logging.INFO` | `%(levelname)s: %(message)s` |
| 2 (`-vv`) | `logging.DEBUG` | `%(levelname)s: %(message)s` |
| 3+ (`-vvv`) | `logging.DEBUG` | `%(levelname)s: %(name)s: %(message)s` |

Quelle: `_get_log_level` (`L65`) und `_get_log_formatter` (`L81`).

---

## 4. Subcommands

### 4.1 `GenerateCsrAndPrivateKeySubcommand`

**Zweck:** Erzeugt lokal einen privaten Schlüssel und eine Certificate Signing Request (CSR), ohne einen Remote-Server zu kontaktieren. Nützlich, wenn eine externe CA das Zertifikat signiert.

**Wichtige Operationen:**
- Parst Krypto-Argumente (Schlüsseltyp, Größe, Kurve, Subject-DN-Felder).
- Ruft `CsrAndPrivateKeyGenerator.generate()` aus `_crypto.py` auf.
- Schreibt die CSR und den privaten Schlüssel in Dateien im angegebenen `CONFIG_DIR`.

**Dateinamenskonvention** (basiert auf `--file-prefix`, Standard `client`):
- Zertifikat: `<prefix>.crt` (über `_cert_filename`, `L337`)
- CSR: `<prefix>.csr` (über `_csr_filename`, `L348`)
- Privater Schlüssel: `<prefix>.key` (über `_private_key_filename`, `L361`)

### 4.2 `ProvisionDxlClientSubcommand`

**Zweck:** Vollständiger Provisionierungs-Workflow — Erzeugen von Schlüssel/CSR, Einreichen der CSR bei einem Remote-Management-Dienst (ePO oder OpenDXL) zur Signierung, Abrufen des signierten Zertifikats und des CA-Bundles sowie Schreiben der vollständigen `dxlclient.config`-Datei.

**Ausführungsablauf** (aus der Business-Flow-Recherche):

| Schritt | Operation | Code-Einstiegspunkt |
|------|-----------|-----------------|
| 1 | CLI-Argumente parsen (Ausgabeverzeichnis, Server-Host, Client-CN) | `ProvisionDxlClientSubcommand.execute` |
| 2 | Privaten Schlüssel und CSR erzeugen | `CsrAndPrivateKeyGenerator.generate` |
| 3 | CSR an den Management-Dienst zur Signierung senden | `ManagementService.invoke_command` |
| 4 | Signiertes Zertifikat, CA-Bundle, Schlüssel und Konfiguration im Ausgabeverzeichnis speichern | `ProvisionDxlClientSubcommand.execute` |

**Serververbindungsargumente** (aus `_get_server_argparser`, `L250`):

| Flag | Metavar | Standard | Beschreibung |
|------|---------|---------|-------------|
| `host` (positional) | `HOST_NAME` | — | Hostname des Management-Dienstes |
| `-u`, `--user` | `USERNAME` | `None` | Benutzer, der beim Management-Dienst registriert ist |
| `-p`, `--password` | `PASSWORD` | `None` | Passwort für den Benutzer des Management-Dienstes |
| `-t`, `--port` | `PORT` | `8443` | Port des Management-Dienstes |
| `-e`, `--truststore` | `TRUSTSTORE_FILE` | `None` | PEM-CA-Datei zur Validierung des Serverzertifikats |
| `--insecure` | — | `False` | Zertifikatsvalidierung vollständig deaktivieren |

**Logik zur Zertifikatsvalidierung** (`_server_verify_from_cli_args`, `L286`):
- Wenn `--insecure` gesetzt ist: gibt `False` zurück (Validierung deaktiviert). Löst einen Fehler aus, wenn mit `--truststore` kombiniert.
- Wenn `--truststore` gesetzt ist: validiert, dass die Datei existiert, und gibt den Dateipfad zurück.
- Andernfalls: gibt `True` zurück (System-CA-Zertifikate verwenden).

### 4.3 `UpdateConfigSubcommand`

**Zweck:** Aktualisieren einer vorhandenen `dxlclient.config`-Datei, beispielsweise zum Hinzufügen neuer Broker oder zum Ändern von Einstellungen, ohne die Zertifikate neu zu generieren.

---

## 5. Gemeinsame Argument-Parser

### 5.1 Konfigurationsverzeichnis (`_get_config_argparser`, `L173`)

| Argument | Metavar | Beschreibung |
|----------|---------|-------------|
| `config_dir` (positional) | `CONFIG_DIR` | Pfad zum Konfigurationsverzeichnis |

### 5.2 Krypto-Optionen (`_get_crypto_argparser`, `L187`)

| Flag | Metavar | Standard | Beschreibung |
|------|---------|---------|-------------|
| `-f`, `--file-prefix` | `PREFIX` | `client` | Dateipräfix für CSR-, Schlüssel- und Zertifikatsdateien |
| `-s`, `--san` | `NAME` | `None` | Subject Alternative Name(s), die dem CSR hinzugefügt werden sollen (nargs=`*`) |
| `-P`, `--passphrase` | `PASS` | `None` | Passwort für den privaten Schlüssel (wird abgefragt, wenn nicht angegeben) |
| `--key-type` | `TYPE` | `rsa` | Typ des privaten Schlüssels: `rsa` oder `ec` (Auswahl aus `KEY_TYPES`) |
| `--key-bits` | `BITS` | `2048` | RSA-Schlüssellänge in Bits (Auswahl aus `RSA_KEY_SIZES`) |
| `--key-curve` | `CURVE` | `secp256r1` | Benannte Kurve für EC-Schlüssel (Auswahl aus `EC_CURVES`) |

**Optionale CSR-Subject-DN-Argumente** (Argumentgruppe `"optional csr subject arguments"`):

| Flag | Metavar | Beschreibung |
|------|---------|-------------|
| `--country` | `COUNTRY` | Land (C) im Subject DN |
| `--state-or-province` | `STATE` | Bundesland oder Provinz (ST) |
| `--locality` | `LOCALITY` | Ort (L) |
| `--organization` | `ORG` | Organisation (O) |
| `--organizational-unit` | `ORG_UNIT` | Organizational Unit (OU) |
| `--email-address` | `EMAIL` | E-Mail-Adresse |

### 5.3 Serververbindung (`_get_server_argparser`, `L250`)

Siehe Abschnitt 4.2 oben.

---

## 6. Mechanismus für Benutzerabfragen

Die CLI unterstützt interaktive Abfragen für sensible oder erforderliche Werte, die nicht auf der Kommandozeile angegeben werden.

### 6.1 `_PromptArg`-Klasse (`L29`)

Eine einfache Datenklasse, die Folgendes enthält:
- `name`: der Attributname in der `argparse.Namespace`
- `title`: der Text, der vor dem Prompt angezeigt wird (z. B. `"server username"`)
- `confirm`: ob der Benutzer den Wert zweimal eingeben muss

### 6.2 `_get_value_from_prompt(title, confirm)` (`L79`)

- Verwendet `getpass.getpass()`, sodass die Eingabe nicht ausgegeben wird.
- Lehnt leere Werte ab.
- Wenn `confirm=True` ist, wird ein zweiter Prompt angezeigt und es wird verlangt, dass beide Werte übereinstimmen.
- Läuft in einer Schleife, bis eine gültige Eingabe erfolgt ist.

### 6.3 `_password_action_prompt(title, confirm)` (`L109`)

Gibt eine Factory für eine benutzerdefinierte `argparse.Action`-Unterklass (`PasswordAction`, `L127`) zurück. Wenn der Argumentwert `None` ist (d. h., das Flag war auf der Kommandozeile vorhanden, aber ohne Wert), wird der interaktive Prompt ausgelöst. Dies wird für `--passphrase` und `--password` verwendet.

### 6.4 `_prompt_required_args(input_args, required_args)` (`L138`)

Durchläuft eine Liste von `_PromptArg`-Objekten. Für jedes Objekt wird, wenn das entsprechende Attribut in `input_args` falsch ist, der Benutzer abgefragt und das Ergebnis gespeichert.

### 6.5 `_prompt_server_args(args)` (`L157`)

Komfortwrapper, der nach `user` und `password` fragt, falls diese noch nicht gesetzt sind:

```python
_prompt_required_args(args,
                      [_PromptArg("user", "server username", confirm=False),
                       _PromptArg("password", "server password", confirm=False)])
```

---

## 7. Kryptografische Hilfsfunktionen

Importiert aus `dxlclient._cli._crypto` (`_cli_subcommands.py:L17–L18`):

| Symbol | Zweck |
|--------|---------|
| `X509Name` | Stark typisierte Darstellung eines X.509-Subject-DN |
| `validate_cert_pem` | Validiert, ob eine Zeichenfolge ein gültiges, PEM-kodiertes Zertifikat ist |
| `CsrAndPrivateKeyGenerator` | Erzeugt einen privaten Schlüssel und eine CSR unter Verwendung des angegebenen Algorithmus |
| `KEY_TYPES` | Erlaubte Schlüsseltypen (z. B. `rsa`, `ec`) |
| `RSA_KEY_SIZES` | Erlaubte RSA-Schlüssellängen (z. B. `2048`, `4096`) |
| `EC_CURVES` | Erlaubte EC-Named Curves (z. B. `secp256r1`, `secp384r1`) |

### 7.1 `get_x509_name_from_cli_args(common_name, args)` (`L316`)

Übersetzt die geparsten CLI-Argumente in ein `X509Name`-Objekt:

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

Orchestriert die Erstellung des `CsrAndPrivateKeyGenerator`, ruft dessen `generate`-Methode auf und schreibt die resultierende CSR und den privaten Schlüssel auf die Festplatte.

---

## 8. Kommunikation mit dem Management Service

Die Klasse `ManagementService` (aus `dxlclient._cli._management_service`) verarbeitet die HTTPS-REST-Kommunikation mit dem entfernten Provisioning-Server. Sie wird von `ProvisionDxlClientSubcommand` verwendet, um:

1. die CSR zur Signatur einzureichen.
2. das signierte Zertifikat abzurufen.
3. das CA-Bundle abzurufen.

Die Serververbindungsparameter (Host, Port, Benutzer, Passwort, Truststore/insecure) werden über `_server_verify_from_cli_args` aus den geparsten CLI-Argumenten abgeleitet.

---

## 9. Artefakte der Konfigurationsdatei

Nach erfolgreicher Provisionierung werden die folgenden Dateien in `CONFIG_DIR` geschrieben:

| Datei | Inhalt |
|------|---------|
| `dxlclient.config` | JSON-Konfigurationsdatei, die die Broker-Liste, die Client-Identität (CN) und die Pfade zu den PKI-Dateien enthält |
| `ca-bundle.crt` | CA-Zertifikatsbundle zur Validierung der Broker-Zertifikate |
| `<prefix>.crt` | Das signierte Zertifikat des Clients |
| `<prefix>.key` | Der private Schlüssel des Clients |
| `<prefix>.csr` | Die Certificate Signing Request (Zwischenartefakt) |

Konstanten, definiert in `_cli_subcommands.py:L24–L25`:
```python
_DXL_CONFIG_FILE_NAME = u"dxlclient.config"
_CA_BUNDLE_FILE_NAME = u"ca-bundle.crt"
```

---

## 10. Verfolgung des Objekt-Lebenszyklus

Das Paket `dxlclient` (`__init__.py`) stellt Infrastruktur bereit, um Instanzen von Client-Objekten zu verfolgen:

- **`_ObjectTracker`** (`L24`): Ein Singleton, der eine thread-sichere Zählung (`_obj_count`) der aktiven DXL-Client-Objekte unter Verwendung eines `RLock` pflegt. Die Methoden umfassen `obj_constructed` (`L50`), `obj_destructed` (`L63`), `obj_count` (`L77`) und `get_instance` (`L85`).
- **`_BaseObject`** (`L98`): Basisklasse für alle Client-Komponenten. Ihr Konstruktor registriert die Instanz beim Tracker (`L105`), und ihr Destruktor meldet sie ab (`L109`).
- **`_NullHandler`** (`L18`): Ein no-op-Logging-Handler, der an den Paket-Logger angehängt wird, um die Standard-Logging-Ausgabe zu unterdrücken.

---

## 11. Sequenzdiagramm: Provisionierungsablauf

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
    Server-->>Mgmt: signiertes Zertifikat + CA-Bundle
    Mgmt-->>Sub: certificate, ca_bundle
    Sub->>Sub: write dxlclient.config, .crt, .key, ca-bundle.crt
    Sub-->>User: Provisionierung abgeschlossen
```

## 12. Wichtige Designentscheidungen

1. **Isolation der Unterbefehle**: Jede Provisionierungsaufgabe ist eine eigenständige Klasse, wodurch es einfach ist, neue Unterbefehle hinzuzufügen, ohne die bestehende Logik zu ändern.
2. **Gemeinsame Argumentgruppen**: Argumente für Krypto, Server und Konfiguration werden einmal definiert und über `argparse`-Eltern in mehrere Unterbefehle übernommen, um Konsistenz sicherzustellen.
3. **Sichere Passwortverarbeitung**: Passwörter werden nie auf stdout ausgegeben; für alle Abfragen von Zugangsdaten wird `getpass` verwendet.
4. **Flexible Zertifikatsvalidierung**: Drei Modi (System-CAs, benutzerdefiniertes Truststore, unsicher) decken sowohl öffentliche als auch private CA-Deployments ab.
5. **Sanfte Fehlerbehandlung**: Bei niedriger Ausführlichkeit werden Fehler protokolliert und der Prozess beendet sich sauber; bei hoher Ausführlichkeit wird der vollständige Traceback für die Fehlersuche beibehalten.