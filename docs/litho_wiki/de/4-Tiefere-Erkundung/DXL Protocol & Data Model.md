Ich habe ausreichende Details aus den Quelldateien gesammelt. Lassen Sie mich die Dokumentation auf Basis des fundierten Quellcode-Kontexts und der wörtlich zitierten Auszüge schreiben, die ich gelesen habe.

# DXL-Protokoll & Datenmodell

## 1. Übersicht

Der Bereich **DXL-Protokoll & Datenmodell** definiert die zentralen Datenstrukturen, die für die Kommunikation über das McAfee/Trellix Data Exchange Layer (DXL)-Gerüst verwendet werden. Die Implementierung ist in zwei Quelldateien verteilt:

- [`dxlclient/message.py`](../../../../dxlclient/message.py) — die Nachrichtenhierarchie (`Message`, `Event`, `Request`, `Response`, `ErrorResponse`) und deren auf msgpack basierende Serialisierungslogik.
- [`dxlclient/broker.py`](../../../../dxlclient/broker.py) — die Klasse `Broker`, die einen DXL-Nachrichtenbroker darstellt, einschließlich URI-Parsing und Verbindungstests.

Dieser Bereich ist ein **Kern-Geschäftsbereich** mit einer Wichtigkeit von 0,95 und einer Komplexität von 0,85. Er wird vom Bereich **DXL-Kommunikationskern** (der die MQTT-Verbindung und die Nachrichtenweiterleitung behandelt) und vom Bereich **Dienstregistrierung & -aufruf** (der `Request`/`Response`-Nachrichten erstellt) genutzt.

Die Modul-Dokumentation in `message.py` beschreibt die vier konkreten Nachrichtentypen und deren Kommunikationssemantik:

- **`Event`** — gesendet über `DxlClient.send_event`; eins-zu-viele (ein Publisher, ein oder mehrere Subscriber zum Zielthema).
- **`Request`** — gesendet über `DxlClient.sync_request` / `DxlClient.async_request`; eins-zu-eins (der Client ruft eine entfernte Dienstmethode auf und erhält eine Antwort).
- **`Response`** — gesendet von Dienstinstanzen über `DxlClient.send_response` nach dem Empfang eines `Request`.
- **`ErrorResponse`** — gesendet vom DXL-Gerüst oder einer Dienstinstanz, um die Unfähigkeit zur Lokalisierung eines Dienstes oder einen internen Fehler anzuzeigen.

Das Modul weist darauf hin, dass einige Dienste bewusst keine `Response` senden (z. B. wenn sie nur zur Informationsammlung verwendet werden), in welchem Fall der Client die asynchrone Form `DxlClient.async_request` verwenden sollte.

---

## 2. Nachrichten-Datenmodell

### 2.1 Basisklasse `Message`

Die Klasse `Message` ist die abstrakte Basisklasse für alle DXL-Nachrichtentypen. Sie wird mit einer Metaklasse deklariert, die sowohl mit Python 2 als auch mit Python 3 kompatibel ist (`message.py:L60`):

```python
class Message(ABCMeta('ABC', (_BaseObject,), {'__slots__': ()})): # compatible metaclass with Python 2 *and* 3
```

Es erbt von `_BaseObject` (aus `dxlclient`) und verwendet `ABCMeta`, um abstrakte Methoden für `message_type`, `_pack_message` und `_unpack_message` durchzusetzen.

#### 2.1.1 Versions- und Typkennzeichner für Nachrichten

Die Klasse definiert eine Protokollversionskonstante sowie numerische Typkennzeichner (`message.py`):

```python
# The message version
MESSAGE_VERSION = 2

MESSAGE_TYPE_REQUEST = 0
"""The numeric type identifier for the :class:`Request` message type"""
MESSAGE_TYPE_RESPONSE = 1
"""The numeric type identifier for the :class:`Response` message type"""
MESSAGE_TYPE_EVENT = 2
"""The numeric type identifier for the :class:`Event` message type"""
MESSAGE_TYPE_ERROR = 3
"""The numeric type identifier for the :class:`ErrorResponse` message type"""
```

Die Standardprotokollversion ist **2** (`MESSAGE_VERSION = 2`). Die numerischen Typ-Identifikatoren ordnen jede konkrete Nachrichtklasse einer einzelnen Ganzzahl zu, die während der Serialisierung verwendet wird.

#### 2.1.2 Konstruktor und versionierte Felder

Der Konstruktor `Message.__init__(self, destination_topic)` (`message.py:L77`) initialisiert Felder, die nach Protokollversion gruppiert sind. Die wörtliche Feldinitialisierung lautet:

```python
def __init__(self, destination_topic):
    """
    Constructor parameters:

    :param destination_topic: The topic to publish the message to
    """
    super(Message, self).__init__()

    ###########
    # Version 0
    ###########
    # The version of the message
    self._version = self.MESSAGE_VERSION
    # The unique identifier for the message
    self._message_id = UuidGenerator.generate_id_as_string()
    # The identifier for the client that is the source of the message
    self._source_client_id = ""
    # The GUID for the broker that is the source of the message
    self._source_broker_id = ""
    # The channel that the message is published on
    self._destination_topic = destination_topic
    # The payload to send with the message
    self._payload = bytes()
    # The set of broker GUIDs to deliver the message to
    self._broker_ids = []
    # The set of client GUIDs to deliver the message to
    self._client_ids = []

    ###########
    # Version 1
    ###########
    # Other fields: way to add fields to message types
    self._other_fields = {}

    ###########
    # Version 2
    ###########
    # The GUID for the tenant that is the source of the message
    self._source_tenant_guid = ""
    # The set of tenant GUIDs to deliver the message to
    self._destination_tenant_guids = []

    ###########
    # Version 3
    ###########
    # The identifier for the client instance that is the source of the message
    self._source_client_instance_id = ""
```

Die Felder sind in vier Protokollversionsgruppen organisiert:

| Version | Feld | Zweck |
|---------|-------|---------|
| 0 | `_version` | Die Version der Nachricht (Standardwert: `MESSAGE_VERSION`) |
| 0 | `_message_id` | Eindeutige Kennung für die Nachricht (UUID), generiert über `UuidGenerator.generate_id_as_string()` |
| 0 | `_source_client_id` | Kennung des Clients, der die Quelle der Nachricht ist |
| 0 | `_source_broker_id` | GUID des Brokers, der die Quelle der Nachricht ist |
| 0 | `_destination_topic` | Der Kanal/das Topic, auf dem die Nachricht veröffentlicht wird |
| 0 | `_payload` | Der anwendungsspezifische Payload (Bytes) |
| 0 | `_broker_ids` | Menge von Broker-GUIDs, an die die Nachricht zugestellt werden soll |
| 0 | `_client_ids` | Menge von Client-GUIDs, an die die Nachricht zugestellt werden soll |
| 1 | `_other_fields` | Wörterbuch zusätzlicher Felder (Erweiterungsmechanismus) |
| 2 | `_source_tenant_guid` | GUID des Tenants, der die Quelle der Nachricht ist |
| 2 | `_destination_tenant_guids` | Menge von Tenant-GUIDs, an die die Nachricht zugestellt werden soll |
| 3 | `_source_client_instance_id` | Kennung der Client-Instanz, die die Quelle der Nachricht ist |

#### 2.1.3 Eigenschaften

Die Klasse stellt die folgenden Eigenschaften bereit (mit Zeilenreferenzen aus `message.py`):

- `version` (`L126`) — die Version der DXL-Nachricht, verwendet zur Bestimmung der verfügbaren Funktionen.
- `message_id` (`L133`) — eindeutige Kennung für die Nachricht (UUID).
- `destination_topic` (`L140`, Setter `L147`) — das Topic, an das die Nachricht veröffentlicht wird.
- `payload` (`L151`, Setter `L158`) — der anwendungsspezifische Payload (Bytes).
- `source_client_id` (`L162`) — Kennung des DXL-Clients, der die Nachricht gesendet hat (wird vom Broker gesetzt, der die Nachricht zunächst empfängt).
- `source_broker_id` (`L169`) — Kennung des DXL-Brokers, mit dem der Ursprungsclient der Nachricht verbunden ist (wird vom initialen Broker gesetzt).
- `message_type` (`L178`) — abstrakte Eigenschaft; der numerische Typ der Nachricht.
- `broker_ids` (`L185`, Setter `L193`) — Menge von Broker-Kennungen, an die die Nachricht geroutet wird; begrenzt, welche Broker die Nachricht erhalten.
- `client_ids` (`L199`, Setter `L207`) — Menge von Client-Kennungen, an die die Nachricht geroutet wird.
- `other_fields` (`L242`, Setter `L251`) — das Erweiterungs-Wörterbuch für Version 1.
- `source_tenant_guid` (`L257`, Setter `L265`) — die Quell-Tenant-GUID für Version 2.
- `destination_tenant_guids` (`L271`, Setter `L280`) — die Ziel-Tenant-GUIDs für Version 2.
- `source_client_instance_id` (`L324`, Setter `L332`) — die Quell-Client-Instanz-Kennung für Version 3.

Der Setter für `broker_ids` (`L193`) normalisiert einen `None`-Wert zu einer leeren Liste:

```python
@broker_ids.setter
def broker_ids(self, broker_guids=None):
    if broker_guids is None:
        broker_guids = []
    self._broker_ids = broker_guids
```

### 2.2 Nachrichten-Serialisierung (msgpack)

Die Serialisierung wird mit der `msgpack`-Bibliothek durchgeführt. Das Modul erzwingt das reine Python-Verhalten von msgpack für plattformübergreifende Konsistenz, indem die Umgebungsvariable vor dem Import gesetzt wird (`message.py`):

```python
import os
os.environ['MSGPACK_PUREPYTHON'] = "1"
# pylint: disable=wrong-import-position
import msgpack
```

Die Serialisierungs-Einstiegspunkte und versionierten Helper sind:

- `_pack_message(self, packer, buf)` (`L213`) — abstrakt; serialisiert den Nachrichtenstatus in einen Byte-Stream.
- `_unpack_message(self, unpacker)` (`L228`) — abstrakt; deserialisiert den Nachrichtenstatus aus einem Byte-Stream.
- `_pack_message_v1(self, packer, buf)` (`L285`) — serialisiert das `other_fields`-Dictionary der Version 1 als flache Liste.
- `_unpack_message_v1(self, unpacker)` (`L298`) — deserialisiert das `other_fields` der Version 1.
- `_pack_message_v2(self, packer, buf)` (`L337`) — serialisiert die Tenant-Felder der Version 2.
- `_unpack_message_v2(self, unpacker)` (`L347`) — deserialisiert die Tenant-Felder der Version 2.
- `_pack_message_v3(self, packer, buf)` (`L356`) — serialisiert das Client-Instanz-Feld der Version 3.
- `_unpack_message_v3(self, unpacker)` (`L365`) — deserialisiert das Client-Instanz-Feld der Version 3.

Die versionierten Pack-/Unpack-Methoden ermöglichen es dem Serializer, nur die Felder auszugeben, die für die aktuelle Protokollversion relevant sind, und wahren so die Abwärtskompatibilität über die DXL-Protokollversionen (v0–v3) hinweg.

Die Byte-Ebenen-Konvertierungs-Helper sind:

- `_to_bytes(self)` (`L373`) — konvertiert die Nachricht in einen Byte-Stream.
- `_from_bytes(raw)` (`L403`) — rekonstruiert eine Nachricht aus einem rohen Byte-Stream.
- `_decode_to_unicode_string(obj)` (`L452`) — dekodiert einen Wert in einen Unicode-String.
- `_unpack_next_unicode_string(unpacker)` (`L456`) — entpackt den nächsten Unicode-String aus dem Stream.
- `_unpack_next_unicode_string_array(unpacker)` (`L460`) — entpackt das nächste Array von Unicode-Strings aus dem Stream.

Das Modul importiert `UuidGenerator` (aus `dxlclient._uuid_generator`) zur Generierung eindeutiger Nachrichtenidentifikatoren und `DxlException` (aus `dxlclient.exceptions`) für die Fehlerbehandlung.

### 2.3 Konkrete Nachricht-Unterklassen

Die vier konkreten Unterklassen sind in `message.py` deklariert:

- `Request(Message)` (`L463`) — dessen Konstruktor `Request.__init__(self, destination_topic)` befindet sich bei `L471`. Der Klassendocstring besagt, dass Request-Nachrichten über `DxlClient.sync_request` und `DxlClient.async_request` gesendet werden und dass diese Kommunikation eins-zu-eins erfolgt. Eine `request`-Eigenschaft wird bei `L591` bereitgestellt.
- `Event` — wird über `DxlClient.send_event` gesendet; eins-zu-viele.
- `Response` — wird über `DxlClient.send_response` gesendet, nachdem eine `Request` empfangen wurde.
- `ErrorResponse` — wird vom Fabric oder einem Service gesendet, um einen Fehler anzuzeigen.

Jede Unterklasse implementiert die abstrakte `message_type`-Eigenschaft (gibt die entsprechende `MESSAGE_TYPE_*`-Konstante zurück) sowie die abstrakten `_pack_message` / `_unpack_message`-Methoden.

---

## 3. Broker-Darstellung

### 3.1 `Broker`-Klasse

Die `Broker`-Klasse (`broker.py:L25`) erbt von `_BaseObject` und stellt einen DXL-Message-Broker dar. Ihr Docstring (`broker.py:L26`–`L38`) dokumentiert drei Möglichkeiten zur Erstellung von Instanzen:

- Direktes Aufrufen des `Broker`-Konstruktors.
- Übergeben eines korrekt formatierten Strings an die statische `Broker.parse`-Methode.
- Beim Erstellen eines `DxlClientConfig`-Objekts über `DxlClientConfig.create_dxl_config_from_file`.

Die Klasse definiert die folgenden Konstanten (`broker.py`):

```python
_FIELD_SEPARATOR = ';'
"""The field separator used by the e :func:`dxlclient.broker.Broker.parse` method"""
_SSL_PROTOCOL = "ssl"
"""The SSL protocol identifier"""
_SSL_PORT = 8883
"""The standard TLS port"""
_WSS_PROTOCOL = "wss"
"""The WSS protocol identifier"""
```

Der Standard-TLS-Port ist **8883** (`_SSL_PORT = 8883`), und die unterstützten Protokolle sind `ssl` und `wss`.

### 3.2 Konstruktor und Eigenschaften

Der Konstruktor `Broker.__init__(self, host_name, unique_id=None, ip_address=None, port=_SSL_PORT)` (`broker.py:L48`) akzeptiert:

- `host_name` — der Hostname oder die IP-Adresse des Brokers (Pflichtfeld).
- `unique_id` — eine eindeutige Kennung für den Broker, die in Protokollierungsnachrichten verwendet wird (optional).
- `ip_address` — eine gültige IP-Adresse, die es ermöglicht, sowohl den Hostnamen als auch die IP-Adresse bei der Verbindung heranzuziehen (optional).
- `port` — der Port des Brokers (Standardwert: 8883).

Der Konstruktor initialisiert außerdem zwei Felder für die Ergebnisse der Verbindungstests:

```python
# The broker response came from the secondary test using the IP address
self._response_from_ip_address = None
# The broker response time in seconds (float, measured with the monotonic clock),
        # or None if no response or not tested
self._response_time = None
```

Die Eigenschaften und deren Validierungsverhalten:

- `unique_id` (`L75`, Setter `L82`) — Der Setter speichert den Wert, wenn er wahr ist, andernfalls eine leere Zeichenfolge.
- `host_name` (`L89`, Setter `L96`) — Der Setter entfernt Klammern um eine IPv6-Adresse mit `re.sub(r"[\[\]]", "", host_name)` und löst `MalformedBrokerUriException("Invalid host name")` aus, wenn der Wert falsch ist.
- `ip_address` (`L105`, Setter `L113`) — Der Setter entfernt Klammern um eine IPv6-Adresse.
- `port` (`L120`, Setter `L127`) — Der Setter validiert über `Broker._is_port_number(port)` und löst `MalformedBrokerUriException("Invalid port")` aus, wenn der Wert ungültig ist.

Die Methode `to_string` (`L133`) gibt eine Zeichenfolgendarstellung für das Logging zurück, z. B. einschließlich der eindeutigen ID, des Hostnamens, der IP-Adresse und des Ports.

### 3.3 URI-Parsing (`parse`)

Die statische Methode `parse(broker_url)` (`broker.py:L146`) gibt eine `Broker`-Instanz aus einer URL der Form `[ssl://]<hostname>[:port]` zurück. Gültige Beispiele, die in der Methode dokumentiert sind:

- `ssl://mybroker:8883`
- `ssl://mybroker`
- `mybroker:8883`
- `mybroker`

Wenn der Port weggelassen wird, ist der Standardwert 8883. Die wortwörtliche Implementierung lautet:

```python
@staticmethod
def parse(broker_url):
    """
    Returns a broker instance corresponding to the specified broker URL of the form:

    ``[ssl://]<hostname>[:port]``

    Valid URLs include:

    - ``ssl://mybroker:8883``
    - ``ssl://mybroker``
    - ``mybroker:8883``
    - ``mybroker``

    If the port is omitted it will be defaulted to 8883.

    :param broker_url: A valid broker URL
    :return: A broker corresponding to the specified broker URL
    """
    broker = Broker(host_name='none')
    elements = broker_url.split("://")
    host_name = broker_url
    protocol = Broker._SSL_PROTOCOL
    port = Broker._SSL_PORT
    if len(elements) == 2:
        protocol = elements[0]
        host_name = elements[1]
    if not host_name:
        raise MalformedBrokerUriException("Invalid broker URI")
    if host_name[-1] != ']':
        if host_name[0] != '[' and host_name.count(':') > 1:
            raise MalformedBrokerUriException("Invalid broker URI")
        host_name_left, _, host_name_right = host_name.rpartition(":")
        if host_name_left:
            host_name = host_name_left
            port = host_name_right
        if host_name[-1] != ']' and ":" in host_name:
            raise MalformedBrokerUriException("Invalid broker URI")
    broker.host_name = host_name
    broker.port = port
    broker.unique_id = UuidGenerator.generate_id_as_string()

    if protocol and protocol.lower() not in [Broker._SSL_PROTOCOL.lower(), Broker._WSS_PROTOCOL.lower()]:
        raise MalformedBrokerUriException("Unknown protocol: " + protocol)

    return broker
```

Wichtige Verhaltensweisen:

- Die URL wird anhand von `"://"` aufgeteilt, um ein optionales Protokollpräfix vom Host zu trennen.
- Der Host wird anhand des letzten `":"` unterteilt, um einen optionalen Port zu extrahieren.
- IPv6-Adressen (in eckigen Klammern) werden durch die `]` / `[`-Prüfungen verarbeitet.
- Das Protokoll muss, falls vorhanden, `ssl` oder `wss` sein (Groß-/Kleinschreibung wird ignoriert); andernfalls wird `MalformedBrokerUriException("Unknown protocol: ...")` ausgelöst.
- Eine `unique_id` wird über `UuidGenerator.generate_id_as_string()` generiert.

Das Modul importiert `MalformedBrokerUriException` (aus `dxlclient.exceptions`) und `UuidGenerator` (aus `dxlclient._uuid_generator`).

### 3.4 Internes Parsen und Verbindungstests

Zusätzliche interne Methoden:

- `_get_array_element_or_none(arr, arr_position)` (`L193`) — gibt das Arrayelement an der angegebenen Position zurück oder `None`, falls außerhalb des Bereichs.
- `_parse(self, broker_string)` (`L196`) — erstellt einen `Broker` aus einer Broker-String im Format `[UniqueId];[Port];[HostName];[IpAddress]` (Felder getrennt durch `_FIELD_SEPARATOR = ';'`).
- `_to_broker_string(self)` (`L220`) — serialisiert den Broker zurück in dieses String-Format.
- `_connect_to_broker(self, **proxy)` (`L239`) — versucht, eine Socket-Verbindung herzustellen, optional unter Verwendung eines SOCKS-Proxy (das Modul importiert `socks`). Vor jeder Probe setzt es `_response_time` und `_response_from_ip_address` auf `None` zurück; anschließend erfasst es die Antwortzeit (in Sekunden, gemessen mit `time.monotonic()`) und, ob die Verbindung über IP oder Hostname erfolgreich war, und befüllt `_response_time` und `_response_from_ip_address`.
- `_is_port_number(port)` (`L288`) — statischer Helper zur Validierung, ob ein Wert eine gültige Portnummer ist.

Das Modul importiert `re`, `socket`, `time`, `logging` und `socks`, um URI-Parsing, Verbindungstests und Proxy-Verarbeitung zu unterstützen.

---

## 4. Domänenbeziehungen und Datenfluss

Die DXL Protocol & Data Model-Domäne wird von der **DXL Communication Core**-Domäne konsumiert. Die folgenden Geschäftsflüsse veranschaulichen, wie die Datenstrukturen für Nachrichten und Broker verwendet werden:

### 4.1 Ablauf der Ereignisveröffentlichung

1. **Erstellen einer Event-Nachricht** — `dxlclient/message.py:Event.__init__` erstellt ein `Event` mit dem Zielthema und der Nutzlast.
2. **Serialisierung der Nachricht** — `dxlclient/message.py:Message._pack_message` serialisiert das `Event` mit msgpack in einen Byte-Stream.
3. **Senden an den Broker** — `dxlclient/client.py:DxlClient.send_event` sendet das serialisierte Ereignis über die MQTT-Verbindung an den Broker.

### 4.2 Verbindungsablauf des DXL-Clients (Broker-Nutzung)

1. **Konfiguration laden und validieren** — `dxlclient/client_config.py:DxlClientConfig.create_dxl_config_from_file` lädt und validiert die `DxlClientConfig`, einschließlich PKI-Zertifikate und Broker-Listen (die `Broker`-Instanzen sind).
2. **MQTT-Client initialisieren** — `dxlclient/client.py:DxlClient.__init__` initialisiert den MQTT-Client mit der Konfiguration und richtet TLS sowie die Reconnect-Logik ein.
3. **Verbindung herstellen** — `dxlclient/client.py:DxlClient.connect` stellt die MQTT-Verbindung zum Broker her und behandelt Reconnect-Versuche, falls die anfängliche Verbindung fehlschlägt.

### 4.3 Ablauf der Dienstregistrierung (Request/Response-Nutzung)

1. **Themen und Callbacks hinzufügen** — `dxlclient/service.py:ServiceRegistrationInfo.add_topic` erstellt eine `ServiceRegistrationInfo`-Instanz und fügt Themen mit den zugehörigen Request-Callbacks hinzu.
2. **Neuregistrierung starten** — `dxlclient/service.py:_ServiceRegistrationHandler.start` startet den Timer für die Neuregistrierung, um den Dienst basierend auf der konfigurierten TTL am Leben zu erhalten.
3. **Registrierungsanfrage senden** — `dxlclient/client.py:DxlClient.send_event` sendet die Dienstregistrierungsanfrage über die MQTT-Verbindung an das DXL-Fabric.

---

## 5. Zusammenfassung der Submodule

Das Domänenmodell umfasst zwei Submodule:

| Submodul | Code-Pfad | Wichtigkeit | Wichtige Funktionen |
|------------|-----------|------------|---------------|
| Nachrichtenserialisierung | [`dxlclient/message.py`](../../../../dxlclient/message.py) | 0.95 | `_pack_message`, `_unpack_message`, `version`, `message_id`, `payload` |
| Broker-Darstellung | [`dxlclient/broker.py`](../../../../dxlclient/broker.py) | 0.85 | `parse`, `_connect_to_broker`, `host_name`, `port` |

- **Nachrichtenserialisierung** implementiert die Logik zum Packen und Entpacken von DXL-Nachrichten in Byte-Streams unter Verwendung von msgpack und unterstützt versionierte Serialisierung, um verschiedene Protokollversionen (v0–v3) zu verarbeiten.
- **Broker-Darstellung** definiert die `Broker`-Klasse, einschließlich der Analyse von Broker-URIs und der Logik für Verbindungstests, und kapselt Verbindungsdetails wie Hostname, IP-Adresse, Port und eindeutige ID.

---

## 6. Wichtige Designüberlegungen

- **Protokollversionierung**: Die Klasse `Message` gruppiert Felder nach Protokollversion (v0–v3) und stellt versionierte Pack-/Unpack-Methoden bereit, was die Abwärtskompatibilität ermöglicht, während sich das DXL-Protokoll weiterentwickelt. Die Standardversion ist `MESSAGE_VERSION = 2`.
- **Plattformübergreifende Serialisierung**: Die Umgebungsvariable `MSGPACK_PUREPYTHON` wird auf `"1"` gesetzt, um ein konsistentes msgpack-Verhalten über verschiedene Plattformen hinweg sicherzustellen.
- **Eindeutige Identifizierung**: Sowohl Nachrichten (`_message_id`) als auch Broker (`unique_id`) verwenden `UuidGenerator.generate_id_as_string()`, um eindeutige Identifikatoren zu erzeugen.
- **Routierungssteuerung**: Die Eigenschaften `broker_ids` und `client_ids` ermöglichen es, eine Nachricht auf bestimmte Broker oder Clients zu beschränken, was eine gezielte Zustellung erlaubt.
- **Erweiterbarkeit**: Das Wörterbuch `other_fields` der Version 1 bietet einen Mechanismus, um Felder zu Nachrichtentypen hinzuzufügen, ohne die bestehende Serialisierung zu beeinträchtigen.
- **Robuste URI-Verarbeitung**: Die Methode `Broker.parse` behandelt optionale Protokollpräfixe, optionale Ports und IPv6-Adressen in eckigen Klammern und löst `MalformedBrokerUriException` für ungültige Eingaben aus.
- **Verbindungstests**: Die Methode `Broker._connect_to_broker` unterstützt optionales SOCKS-Proxying und protokolliert die Antwortzeit sowie den Verbindungspfad (IP-Adresse vs. Hostname) für Diagnosezwecke.

---

## 7. Quellenverweise

- [`dxlclient/message.py`](../../../../dxlclient/message.py) — Basisklasse `Message` (`L60`), Konstruktor und versionierte Felder (`L77`), Eigenschaften (`L126`–`L332`), Serialisierungsmethoden (`L213`–`L460`), Unterklasse `Request` (`L463`–`L591`).
- [`dxlclient/broker.py`](../../../../dxlclient/broker.py) — Klasse `Broker` (`L25`), Konstanten (`L39`–`L46`), Konstruktor (`L48`), Eigenschaften (`L75`–`L127`), `to_string` (`L133`), `parse` (`L146`), interne Analyse (`L193`–`L220`), `_connect_to_broker` (`L239`), `_is_port_number` (`L288`).