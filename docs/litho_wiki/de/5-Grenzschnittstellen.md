# Dokumentation der Systemgrenzschicht

Dieses Dokument beschreibt die externen Aufrufschichten des Systems, einschließlich CLI-Befehlen, API-Endpoints, Konfigurationsparametern und anderen Grenzmechanismen.

## Command Line Interface (CLI)

### python -m dxlclient

**Beschreibung**: Haupteinstiegspunkt für das DXL-Client-CLI-Tool. Unterstützt globale Flags für Ausführlichkeitsgrad und Silent-Modus und registriert dynamisch Unterbefehle für Provisionierung, Zertifikatsverwaltung und Konfiguration.

**Quelldatei**: [`dxlclient/_cli/__init__.py`](../../../dxlclient/_cli/__init__.py)

**Optionen**:

- `--silent`(flag): optional - Unterdrückt alle Ausgaben außer Fehlermeldungen. (Standard: `false`)
- `--verbose, -v`(count): optional - Erhöht den Ausführlichkeitsgrad. Kann mehrfach angegeben werden, um die Debug-Details zu erhöhen. (Standard: `0`)

**Verwendungsbeispiele**:

```bash
python -m dxlclient --verbose
```

```bash
python -m dxlclient --silent
```

```bash
python -m dxlclient <subcommand> [args]
```

### python -m dxlclient generatecsr

**Beschreibung**: Erzeugt einen privaten Schlüssel und einen Certificate Signing Request (CSR) für ein DXL-Client-Zertifikat (unterstützt `--key-type rsa|ec`, `--key-bits 2048|3072|4096`, `--key-curve` und `--san`).

**Quelldatei**: [`dxlclient/_cli/_cli_subcommands.py`](../../../dxlclient/_cli/_cli_subcommands.py)

**Verwendungsbeispiel**:

```bash
python -m dxlclient generatecsr <config_dir> <common_or_csr_file_name> --key-type rsa --key-bits 3072
```

### python -m dxlclient provisionconfig

**Beschreibung**: Erzeugt einen CSR (oder nutzt einen vorhandenen), lässt das Client-Zertifikat von ePO oder der OpenDXL Console signieren, lädt CA-Kette und Broker-Liste herunter und schreibt `dxlclient.config`.

**Quelldatei**: [`dxlclient/_cli/_cli_subcommands.py`](../../../dxlclient/_cli/_cli_subcommands.py)

**Optionen**:

- `-u, --user` (string): Benutzername für den Management-Server
- `-p, --password` (string): Passwort für den Management-Server
- `-t, --port` (int): Port des Management-Servers (Standard: `8443`)
- `-e, --truststore` (file): CA-Zertifikatsdatei zur Prüfung des Management-Servers (schaltet `VERIFY_X509_STRICT` für die Orion-CA unter Python 3.13+ ab)
- `--insecure` (flag): Deaktiviert die TLS-Prüfung gegen den Management-Server (nicht mit `-e` kombinierbar)

**Verwendungsbeispiel**:

```bash
python -m dxlclient provisionconfig <config_dir> <host_name> <common_or_csr_file_name> -u <user> -p <password> -t 8443 -e <ca_file>
```

### python -m dxlclient updateconfig

**Beschreibung**: Aktualisiert CA-Bundle und Broker-Liste in einer vorhandenen `dxlclient.config` über ePO oder die OpenDXL Console.

**Quelldatei**: [`dxlclient/_cli/_cli_subcommands.py`](../../../dxlclient/_cli/_cli_subcommands.py)

**Verwendungsbeispiel**:

```bash
python -m dxlclient updateconfig <config_dir> <host_name> -u <user> -p <password> -t 8443 -e <ca_file>
```

## API-Schnittstellen

### MQTT ssl://<broker_hostname>:<broker_port>

**Beschreibung**: MQTT-Verbindung zum DXL Broker zum Veröffentlichen und Abonnieren von Events und Diensten. Der Client authentifiziert sich mit einem Client-Zertifikat und einem privaten Schlüssel und validiert den Broker mit einem CA-Bundle.

**Quelldatei**: [`dxlclient/client.py`](../../../dxlclient/client.py)

**Anfrageformat**: msgpack-serialisierte DXL-Nachricht

**Antwortformat**: msgpack-serialisierte DXL-Nachricht

**Authentifizierung**: TLS-Client-Zertifikat (mTLS)

### MQTT über WebSocket wss://<broker_hostname>:<broker_websockets_port>

**Beschreibung**: WebSocket-Verbindung zum DXL Broker für Umgebungen, in denen eine direkte TCP-Verbindung nicht verfügbar ist. Verwendet dieselbe PKI-Authentifizierung wie die Standard-MQTT-Verbindung.

**Quelldatei**: [`dxlclient/client.py`](../../../dxlclient/client.py)

**Anfrageformat**: msgpack-serialisierte DXL-Nachricht

**Antwortformat**: msgpack-serialisierte DXL-Nachricht

**Authentifizierung**: TLS-Client-Zertifikat (mTLS)

### HTTPS https://<epo_server>:<port>/remote/...

**Beschreibung**: HTTPS-Remote-API-Interaktion mit dem ePO-Server für die Client-Provisionierung, Zertifikatssignierung und den Abruf der Broker-Liste in On-Premises-Deployments.

**Quelldatei**: [`dxlclient/_cli/_management_service.py`](../../../dxlclient/_cli/_management_service.py)

**Anfrageformat**: Form- / Query-Parameter über HTTPS

**Antwortformat**: JSON / Klartext (von ePO mit `OK:` eingeleitet)

**Authentifizierung**: HTTP Basic Authentication

### HTTPS https://<opendxl_console>:<port>/remote/...

**Beschreibung**: HTTPS-Remote-API-Interaktion mit der OpenDXL Console für die Client-Provisionierung in Open-Source-Deployments.

**Quelldatei**: [`dxlclient/_cli/_management_service.py`](../../../dxlclient/_cli/_management_service.py)

**Anfrageformat**: Form- / Query-Parameter über HTTPS

**Antwortformat**: JSON / Klartext

**Authentifizierung**: HTTP Basic Authentication

## Integrationsvorschläge

### Bibliotheksintegration

Integrieren Sie die DXL-Client-Bibliothek in Python-Anwendungen, indem Sie ein `DxlClientConfig`-Objekt erstellen und einen `DxlClient` instanziieren. Die Konfiguration kann aus einer Datei geladen oder programmatisch aufgebaut werden.

**Beispielcode**:

```python
from dxlclient.client import DxlClient
from dxlclient.client_config import DxlClientConfig

config = DxlClientConfig.create_dxl_config_from_file('dxlclient.config')
client = DxlClient(config)
client.connect()
```

**Best Practices**:

- Verwenden Sie Umgebungsvariablen für sensible Werte wie Proxy-Anmeldedaten
- Validieren Sie Konfigurationsdateien vor der Bereitstellung mit dem CLI-Konfigurationsbefehl
- Speichern Sie Zertifikatsdateien in sicheren Speicherorten mit eingeschränkten Berechtigungen
- Verwenden Sie die DxlClientConfig-Klasse für die programmatische Konfiguration in Anwendungen

### CLI-Automatisierung

Verwenden Sie das CLI-Tool für Client-Provisionierungs-Workflows, einschließlich CSR-Erstellung, Zertifikatsprovisionierung und Aktualisierung der Broker-Liste gegen ePO oder die OpenDXL Console.

**Beispielcode**:

```bash
python -m dxlclient generatecsr <config_dir> <common_or_csr_file_name> --key-bits 3072
python -m dxlclient provisionconfig <config_dir> <host_name> <common_or_csr_file_name> -u <user> -p <password> -t 8443 -e <ca_file>
python -m dxlclient updateconfig <config_dir> <host_name> -u <user> -p <password> -t 8443 -e <ca_file>
```

**Best Practices**:

- Verwenden Sie das CLI-Tool für die anfängliche Provisionierung und die Zertifikatserstellung
- Automatisieren Sie Konfigurationsupdates in CI/CD-Pipelines
- Validieren Sie die Broker-Verbindung, bevor Sie Anwendungen bereitstellen

### MQTT-Verbindung

Konfigurieren Sie den DXL-Client für eine sichere MQTT-Kommunikation mit dem DXL-Broker. Stellen Sie sicher, dass für Produktionsumgebungen die entsprechenden TLS-Einstellungen, das Zertifikatsmanagement und das Reconnect-Verhalten konfiguriert sind.

**Beispielcode**:

```python
config = DxlClientConfig(
    broker_ca_bundle='ca-bundle.crt',
    cert_file='client.crt',
    private_key='client.key',
    brokers=[Broker(host_name='broker.example.com', unique_id='broker1', ip_address='10.0.0.1', port=8883)]
)
```

**Best Practices**:

- Verwenden Sie TLS 1.2 oder höher für alle Verbindungen
- Rotieren Sie Zertifikate regelmäßig
- Überwachen Sie die Verbindungsqualität und Reconnection-Events
- Nutzen Sie die integrierte Reconnection-Logik für resiliente Deployments
