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

### python -m dxlclient config

**Beschreibung**: Verwalten der Konfigurationsdateien des DXL-Clients. Ermöglicht das Erstellen, Aktualisieren und Validieren von Konfigurationsdateien, die Zertifikatspfade und Broker-Listen enthalten.

**Quelldatei**: [`dxlclient/_cli/_cli_subcommands.py`](../../../dxlclient/_cli/_cli_subcommands.py)

**Optionen**:

- `--config-file, -c`(string): erforderlich – Pfad zur Konfigurationsdatei des DXL-Clients.

**Beispiele für die Verwendung**:

```bash
python -m dxlclient config create --config-file dxlclient.config
```

```bash
python -m dxlclient config update --config-file dxlclient.config
```

### python -m dxlclient cert

**Beschreibung**: Erstellen und Verwalten von Client-Zertifikaten für den DXL-Zugriff. Unterstützt das Erstellen selbstsignierter Zertifikate oder das Anfordern signierter Zertifikate von ePO/OpenDXL.

**Quelldatei**: [`dxlclient/_cli/_cli_subcommands.py`](../../../dxlclient/_cli/_cli_subcommands.py)

**Optionen**:

- `--config-file, -c`(string): erforderlich – Pfad zur DXL-Client-Konfigurationsdatei.

**Beispiele für die Verwendung**:

```bash
python -m dxlclient cert create --config-file dxlclient.config
```

```bash
python -m dxlclient cert request --config-file dxlclient.config
```

## API-Schnittstellen

### MQTT tcp://<broker_hostname>:<broker_port>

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

### HTTPS https://<epo_server>/api/...

**Beschreibung**: HTTPS-REST-API-Interaktion mit dem ePO-Server für die Client-Provisionierung, die Zertifikatssignierung und die Abrufung der Broker-Liste in On-Premises-Deployments.

**Quelldatei**: [`dxlclient/_cli/_management_service.py`](../../../dxlclient/_cli/_management_service.py)

**Anfrageformat**: JSON

**Antwortformat**: JSON

**Authentifizierung**: API-Key oder Session-Token

### HTTPS https://<opendxl_console>/api/...

**Beschreibung**: HTTPS-REST-API-Interaktion mit der OpenDXL-Konsole für die Client-Provisionierung in Cloud- oder Open-Source-Deployments.

**Quelldatei**: [`dxlclient/_cli/_management_service.py`](../../../dxlclient/_cli/_management_service.py)

**Anfrageformat**: JSON

**Antwortformat**: JSON

**Authentifizierung**: API-Key oder Session-Token

## Integrationsvorschläge

<!-- UNUEBERSETZT: Inline-Code veraendert (fehlt [], neu ['DxlClientConfig', 'DxlClient']) -->
### Library Integration

Integrate the DXL client library into Python applications by creating a DxlClientConfig object and instantiating a DxlClient. The configuration can be loaded from a file or constructed programmatically.

**Example Code**:

```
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

Verwenden Sie das CLI-Tool für Client-Provisionierungs-Workflows, einschließlich der Zertifikatserstellung und der Konfigurationsverwaltung. Die CLI unterstützt verschiedene Provisionierungsmethoden, darunter ePO, OpenDXL und externe CAs.

**Beispielcode**:

```
python -m dxlclient config create --config-file dxlclient.config
python -m dxlclient cert create --config-file dxlclient.config
python -m dxlclient cert request --config-file dxlclient.config
```

**Best Practices**:

- Verwenden Sie das CLI-Tool für die anfängliche Provisionierung und die Zertifikatserstellung
- Automatisieren Sie Konfigurationsupdates in CI/CD-Pipelines
- Validieren Sie die Broker-Verbindung, bevor Sie Anwendungen bereitstellen

### MQTT-Verbindung

Konfigurieren Sie den DXL-Client für eine sichere MQTT-Kommunikation mit dem DXL-Broker. Stellen Sie sicher, dass für Produktionsumgebungen die entsprechenden TLS-Einstellungen, das Zertifikatsmanagement und das Reconnect-Verhalten konfiguriert sind.

**Beispielcode**:

```
config = DxlClientConfig(
    broker_ca_bundle='ca_bundle.pem',
    cert_file='client_cert.pem',
    private_key='client_key.pem',
    brokers=[Broker('broker1', 8883, 'broker.example.com', '10.0.0.1')]
)
```

**Best Practices**:

- Verwenden Sie TLS 1.2 oder höher für alle Verbindungen
- Rotieren Sie Zertifikate regelmäßig
- Überwachen Sie die Verbindungsqualität und Reconnection-Events
- Nutzen Sie die integrierte Reconnection-Logik für resiliente Deployments


---

**Analyse-Vertrauenswürdigkeit**: 9,2/10
