# DXL-Kommunikationskern

## 1. Übersicht

Der **DXL-Kommunikationskern** ist der zentrale Bereich des Projekts `opendxl-client-python`. Er ist dafür verantwortlich, die Verbindung zwischen einer Python-Anwendung und dem McAfee/Trellix Data Exchange Layer (DXL)-Fabric über MQTT herzustellen, aufrechtzuerhalten und zu verwalten. Er steuert den gesamten Lebenszyklus des Clients, die Weiterleitung eingehender und ausgehender Nachrichten sowie die Zustellung von Ereignissen, Anfragen und Antworten an benutzerdefinierte Callbacks.

Der Bereich besteht aus drei eng gekoppelten Untermodulen, die jeweils durch eine dedizierte Quelldatei unterstützt werden:

| Untermodul | Quelldatei | Verantwortung |
|---|---|---|
| Client-Verbindungsverwaltung | [`dxlclient/client.py`](../../../../dxlclient/client.py) | Lebenszyklus der MQTT-Verbindung, TLS, Reconnect, Thread-Verwaltung |
| Nachrichtenweiterleitung | [`dxlclient/_callback_manager.py`](../../../../dxlclient/_callback_manager.py) | Weiterleitung eingehender Nachrichten an Callbacks nach Kanal/Wildcard |
| Lebenszyklusverwaltung von Anfragen | [`dxlclient/_request_manager.py`](../../../../dxlclient/_request_manager.py) | Verfolgung offener Anfragen und Verarbeitung von Antworten |

Der Kern ist der „Haupt“-Einstiegspunkt des SDKs: Wie im Docstring von `DxlClient` angegeben, ist er „für alle Kommunikation mit dem Data Exchange Layer (DXL)-Fabric verantwortlich (er kann als die 'Haupt'-Klasse betrachtet werden). Alle anderen Klassen existieren, um die vom Client bereitgestellten Funktionen zu unterstützen“ (`client.py:L263-L265`).

---

## 2. Architektur

Die drei Untermodule arbeiten zusammen, um eine Anfrage/Antwort- und Ereignis-Pipeline zu bilden:

```mermaid
flowchart TD
    subgraph Core["DXL-Kommunikationskern"]
        Client["DxlClient (client.py)"]
        CBM["_CallbackManager (_callback_manager.py)"]
        RM["RequestManager (_request_manager.py)"]
    end
    Broker["DXL-Broker (MQTT über TLS)"]

    Client -->|"send_event / _send_request"| Broker
    Broker -->|"_on_message"| Client
    Client -->|"Eingehende Nachricht weiterleiten"| CBM
    Client -->|"Antwort weiterleiten"| RM
    RM -->|"on_response"| Client
    CBM -->|"fire_message"| User["Benutzer-Callbacks"]
    RM -->|"Wartenden / Callback benachrichtigen"| User
```

- **`DxlClient`** besitzt den Paho-MQTT-Client und leitet Paho-Ereignisse (`_on_connect`, `_on_disconnect`, `_on_message`) in die Logik des DxlClient weiter.
- **`_CallbackManager`** (und seine Unterklassen) verwaltet die Zuordnung von Kanälen zu Callbacks und verteilt die Nachrichten.
- **`RequestManager`** verfolgt ausstehende Requests und löst sie auf, wenn eine Antwort eintrifft.

---

## 3. Verwaltung der Client-Verbindung (`client.py`)

Die Klasse `DxlClient` (`client.py:L260`) kapselt den Paho-MQTT-Client und verwaltet den Verbindungsstatus, Abonnements und die Nachrichtenverteilung. Sie unterstützt das Context-Manager-Protokoll zur Ressourcenbereinigung und verwaltet einen Thread-Pool für die Nachrichtenverarbeitung sowie einen Request-Manager für synchrone und asynchrone Service-Aufrufe. Die Konfiguration wird durch `DxlClientConfig` gesteuert, und es werden sowohl Standard-MQTT- als auch WebSocket-Verbindungen unterstützt.

### 3.1 Paho-Ereignis-Bridge-Funktionen

Das Modul definiert modulweite Callback-Funktionen, die Paho-Ereignisse in die Logik des DxlClient leiten:

| Funktion | Zeile | Zweck |
|---|---|---|
| `_on_connect(client, userdata, flags, rc)` | `client.py:L57` | Wird aufgerufen, wenn der Client eine Verbindung zum Broker herstellt |
| `_on_connect_run(client, userdata, rc)` | `client.py:L72` | Worker-Methode, die bei Verbindungsaufbau aufgerufen wird |
| `_on_disconnect(client, userdata, rc)` | `client.py:L112` | Wird aufgerufen, wenn der Client die Verbindung trennt |
| `_on_disconnect_run(client, userdata, rc)` | `client.py:L126` | Worker-Methode, die bei Verbindungstrennung aufgerufen wird |
| `_on_message(client, userdata, msg)` | `client.py:L162` | Wird für jede empfangene Nachricht auf einem abonnierten Topic aufgerufen |
| `_on_log(client, userdata, level, buf)` | `client.py:L190` | Logging-Hook |
| `_on_subscribe(client, userdata, mid, granted_qos)` | `client.py:L215` | Bestätigung des Abonnements |
| `_on_unsubscribe(client, userdata, mid)` | `client.py:L235` | Bestätigung der Abmeldung |

### 3.2 Öffentliche und Lifecycle-Methoden

| Methode | Zeile | Zweck |
|---|---|---|
| `__init__(self, config)` | `client.py:L323` | Initialisiert den MQTT-Client mit der Konfiguration und richtet TLS sowie die Reconnect-Logik ein |
| `__del__(self)` | `client.py:L452` | Destruktor |
| `__enter__(self)` | `client.py:L460` | Einstieg in den Kontextmanager |
| `__exit__(self, exc_type, exc_value, trace)` | `client.py:L464` | Verlassen des Kontextmanagers / Bereinigung |
| `config(self)` | `client.py:L469` | Stellt die Client-Konfiguration bereit |
| `connected(self)` | `client.py:L480` | Stellt den Verbindungsstatus bereit |
| `connect(self)` | `client.py:L491` | Stellt die MQTT-Verbindung her und behandelt Reconnect-Versuche |
| `_apply_tls_min_version(self, tls_min_version)` | `client.py:L550` | Wendet die konfigurierte minimale TLS-Version an |
| `_get_tls_protocol()` | `client.py:L569` | Ermittelt das TLS-Protokoll |
| `_start_connect_thread(self, connect_retries=-1)` | `client.py:L578` | Startet den Verbindungsthread mit Retry-Logik |
| `destroy(self)` | `client.py:L610` | Zerstört den Client |
| `_destroy(self, wait_complete=True)` | `client.py:L633` | Interne Zerstörung mit optionalem Warten |
| `disconnect(self)` | `client.py:L659` | Trennt die Verbindung zum Broker |

### 3.3 Verbindungsablauf

Der DXL-Client-Verbindungsablauf verläuft wie folgt:

1. **Konfigurationsverwaltung** — `DxlClientConfig.create_dxl_config_from_file` lädt und validiert die `DxlClientConfig`, einschließlich PKI-Zertifikate und Broker-Listen.
2. **Client-Verbindungsverwaltung** — `DxlClient.__init__` (`client.py:L323`) initialisiert den MQTT-Client mit der Konfiguration und richtet TLS sowie die Reconnect-Logik ein.
3. **Client-Verbindungsverwaltung** — `DxlClient.connect` (`client.py:L491`) stellt die MQTT-Verbindung zum Broker her und behandelt Reconnect-Versuche, falls die anfängliche Verbindung fehlschlägt.

Ein repräsentatives Nutzungbeispiel ist im Klassendocstring dokumentiert (`client.py:L270-L277`):

```python
from dxlclient.broker import Broker
from dxlclient.client import DxlClient
from dxlclient.client_config import DxlClientConfig

# Create the client configuration
config = DxlClientConfig(
```

## 4. Nachrichtenzustellung (`_callback_manager.py`)

Die Klasse `_CallbackManager` verwaltet eine thread-sichere Map von Callbacks nach Kanal und unterstützt Wildcard-Matching über den Helper `_has_wildcard`. Sie stellt Methoden bereit, um Nachrichten an registrierte Callbacks hinzuzufügen, zu entfernen und auszulösen. Unterklassen (`_RequestCallbackManager`, `_ResponseCallbackManager`, `_EventCallbackManager`) überschreiben die Validierungs- und Auslöselogik, um spezifische Nachrichtentypen zu verarbeiten.

### 4.1 Wildcard-Helper

```python
# _callback_manager.py:L22
def _has_wildcard(channel_name):
```

Die Hilfsfunktion gibt zurück, ob ein Kanalname mit `#` endet. Sie löst `ValueError("Channel name should be str class")` aus, wenn das Argument kein String ist.

### 4.2 Basis-Klassenstatus

Die Klasse `_CallbackManager` (`_callback_manager.py:L34`) erbt von `_BaseObject` und initialisiert in `__init__` (`_callback_manager.py:L35`) den folgenden Status:

```python
# _callback_manager.py:L39
self.lock = threading.RLock()
# _callback_manager.py:L41
self.callbacks_by_channel = {}
```

- `self.lock` — ein Read-/Write-Lock zur Behandlung der Parallelität bei Registrierung und Auslösung.
- `self.callbacks_by_channel` — eine Map registrierter Listener nach Kanalname (ein leerer Schlüssel gibt alle Kanäle an).

### 4.3 Kernmethoden

| Methode | Zeile | Zweck |
|---|---|---|
| `validate_callback(self, callback)` | `_callback_manager.py:L45` | Validiert, dass `callback` ein gültiges `MessageCallback` ist |
| `_get_callbacks_by_channel_copy(self)` | `_callback_manager.py:L62` | Gibt eine Kopie der Kanal-Map für sichere Mutation zurück |
| `add_callback(self, channel="", callback=None)` | `_callback_manager.py:L81` | Fügt einen Callback für einen Kanal hinzu; gibt `True` zurück, wenn hinzugefügt |
| `remove_callback(self, channel="", callback=None)` | `_callback_manager.py:L113` | Entfernt einen Callback für einen Kanal; gibt `True` zurück, wenn entfernt |
| `fire_message(self, message)` | `_callback_manager.py:L151` | Löst eine Nachricht für alle relevanten Listener aus |
| `_fire_message(self, callbacks, message)` | `_callback_manager.py:L192` | Interne Weiterleitung an eine Liste von Callbacks |
| `handle_fire(self, callback, message)` | `_callback_manager.py:L204` | Hook für Unterklassen, um die eigentliche Aufrufausführung durchzuführen |

Die Methode `fire_message` iteriert über globale, spezifische und Wildcard-Kanäle, um sicherzustellen, dass alle relevanten Listener benachrichtigt werden. Die Methode `add_callback` verwendet `_get_callbacks_by_channel_copy`, um Probleme mit parallelen Lesern zu vermeiden, und setzt `self.wildcarding_enabled = True`, wenn ein Wildcard-Kanal registriert wird.

### 4.4 Unterklassen

| Unterklasse | Zeile | Zweck |
|---|---|---|
| `_RequestCallbackManager(_CallbackManager)` | `_callback_manager.py:L215` | Manager für `RequestCallback`-Nachrichten-Callbacks |
| `_ResponseCallbackManager(_CallbackManager)` | `_callback_manager.py:L253` | Manager für `ResponseCallback`-Nachrichten-Callbacks |
| `_EventCallbackManager(_CallbackManager)` | `_callback_manager.py:L291` | Manager für `EventCallback`-Nachrichten-Callbacks |

Jede Unterklasse überschreibt `validate_callback` und `handle_fire`:

- `_RequestCallbackManager.validate_callback` (`_callback_manager.py:L220`), `handle_fire` (`_callback_manager.py:L236`)
- `_ResponseCallbackManager.validate_callback` (`_callback_manager.py:L258`), `handle_fire` (`_callback_manager.py:L274`)
- `_EventCallbackManager.validate_callback` (`_callback_manager.py:L296`), `handle_fire` (`_callback_manager.py:L312`)

---

## 5. Verwaltung des Request-Lebenszyklus (`_request_manager.py`)

Die Klasse `RequestManager` (`_request_manager.py:L22`) erbt von `ResponseCallback` und „verfolgt ausstehende Requests und benachrichtigt die zuständigen Parteien (Aufruf eines Response-Callbacks, Benachrichtigung eines wartenden Objekts usw.), wenn eine entsprechende Response empfangen wird.“ Ihr Zweck besteht darin, mit einer `DxlClient`-Instanz zusammenzuarbeiten.

### 5.1 Interner Zustand

Der Konstruktor `__init__(self, client)` (`_request_manager.py:L34`) legt den folgenden Zustand fest:

- `self.callback_map` — Map von `ResponseCallback`-Instanzen, indexiert über die Request-Nachrichtenkennung (für asynchrone Requests).
- `self.sync_wait_message_lock` — `threading.RLock()` für Request-Threads, die auf eine Response warten (synchron).
- `self.sync_wait_message_condition` — `threading.Condition(self.sync_wait_message_lock)`.
- `self.sync_wait_message_ids` — Menge von Request-Nachrichtenkennungen, die auf eine Response warten (synchron).
- `self.sync_wait_message_responses` — Map der empfangenen Responses, indexiert über die Request-Nachrichtenkennung (synchron).
- `self.current_request_message_lock` — `threading.RLock()` für aktuelle Request-Kennungen.
- `self.current_request_message_ids` — Menge von Request-Nachrichtenkennungen, die gerade verarbeitet werden.
- `self.client` — der zugehörige Client.

Der Konstruktor registriert sich zudem als `ResponseCallback` für alle Kanäle:

```python
# _request_manager.py (in __init__)
self.client.add_response_callback("", self)
```

### 5.2 Öffentliche Methoden

| Methode | Zeile | Zweck |
|---|---|---|
| `destroy(self)` | `_request_manager.py:L62` | Gibt Ressourcen frei (setzt `self.client = None`) |
| `add_current_request(self, message_id)` | `_request_manager.py:L66` | Fügt eine Nachrichten-ID zum „aktuellen" In-Prozess-Set hinzu |
| `remove_current_request(self, message_id)` | `_request_manager.py:L77` | Entfernt eine Nachrichten-ID aus dem „aktuellen" Set |
| `get_current_request_queue_size(self)` | `_request_manager.py:L88` | Gibt die Größe der aktuellen Request-Warteschlange zurück |
| `sync_request(self, request, wait)` | `_request_manager.py:L96` | Führt einen synchronen Request mit Timeout aus |
| `async_request(self, request, response_callback)` | `_request_manager.py:L119` | Führt einen asynchronen Request aus |
| `register_wait_for_response(self, request)` | `_request_manager.py:L143` | Registriert ein synchrones Warten vor dem Senden |
| `unregister_wait_for_response(self, request)` | `_request_manager.py:L156` | Meldet ein synchrones Warten ab |
| `register_async_callback(self, request, response_callback)` | `_request_manager.py:L170` | Registriert einen asynchronen Callback, der über die Nachrichten-ID adressiert wird |
| `unregister_async_callback(self, message_id)` | `_request_manager.py:L179` | Meldet einen asynchronen Callback ab |
| `_get_async_callback_count(self)` | `_request_manager.py:L192` | Gibt die Anzahl der registrierten asynchronen Callbacks zurück |
| `wait_for_response(self, request, wait)` | `_request_manager.py:L199` | Blockiert, bis eine Antwort empfangen wurde oder das Timeout abgelaufen ist |
| `on_response(self, response)` | `_request_manager.py:L226` | Wird aufgerufen, wenn eine Antwort empfangen wird; benachrichtigt den Wartenenden oder den Callback |

### 5.3 Synchron vs. asynchron

**Synchron (`sync_request`, `_request_manager.py:L96`):**
1. `register_wait_for_response(request)` — die Registrierung erfolgt *vor* dem Senden, um den Fall zu berücksichtigen, dass die Antwort sofort empfangen wird.
2. `add_current_request(request.message_id)`.
3. `self.client._send_request(request)`.
4. `response = self.wait_for_response(request, wait)`.
5. In `finally`-Blöcken: `remove_current_request` und `unregister_wait_for_response`.

**Asynchron (`async_request`, `_request_manager.py:L119`):**
1. Falls `response_callback` nicht `None` ist, wird `register_async_callback(request, response_callback)` aufgerufen.
2. `add_current_request(request.message_id)`.
3. `self.client._send_request(request)`.
4. Bei einer Ausnahme: den asynchronen Callback abmelden (adressiert über `request.message_id`, nicht über das Zielthema) und den aktuellen Request entfernen, dann die Ausnahme erneut auslösen.

Die Methode `on_response` (`_request_manager.py:L226`) wird aufgerufen, wenn eine Antwort empfangen wird, und benachrichtigt den zuständigen Wartenenden oder Callback.

---

## 6. Geschäftsabläufe zwischen Modulen

### 6.1 Ablauf der Ereignisveröffentlichung

1. **Serialisierung der Nachricht** — `Event.__init__` erstellt eine Event-Nachricht mit dem Zielthema und der Nutzlast.
2. **Serialisierung der Nachricht** — `Message._pack_message` serialisiert das Event in einen Byte-Stream unter Verwendung von msgpack.
3. **Verwaltung der Client-Verbindung** — `DxlClient.send_event` sendet das serialisierte Event über die MQTT-Verbindung an den Broker.

### 6.2 Ablauf der Dienstregistrierung

1. **Dienstregistrierung** — `ServiceRegistrationInfo.add_topic` erstellt eine Instanz von `ServiceRegistrationInfo` und fügt Themen mit den zugehörigen Request-Callbacks hinzu.
2. **Neuregistrierung des Dienstes** — `_ServiceRegistrationHandler.start` startet den Timer für die Neuregistrierung, um den Dienst basierend auf der konfigurierten TTL aktiv zu halten.
3. **Verwaltung der Client-Verbindung** — `DxlClient.send_event` sendet die Anfrage zur Dienstregistrierung über die MQTT-Verbindung an das DXL-Fabric.

---

## 7. Threading- und Parallelitätsmodell

Die Kernkomponente verwendet Standard-`threading`-Primitiven, um den gleichzeitigen Zugriff zu verwalten:

- **`_CallbackManager`** verwendet eine `threading.RLock()` (`_callback_manager.py:L39`), um Registrierung und Auslösung zu schützen, und nutzt Copy-on-Write-Semantik über `_get_callbacks_by_channel_copy` (`_callback_manager.py:L62`), damit Leser auf die Channel-Map zugreifen können, ohne das Lock zu halten.
- **`RequestManager`** verwendet ein `RLock` sowie eine `Condition` (`_request_manager.py`), um den gleichzeitigen Zugriff auf den Zustand synchroner Requests zu verwalten, sowie separate Locks für die Menge der aktuellen Requests und die Map der asynchronen Callbacks.
- **`DxlClient`** verwaltet einen Thread-Pool für die Nachrichtenverarbeitung und einen dedizierten Connect-Thread (`_start_connect_thread`, `client.py:L578`) für die Reconnect-Logik.

---

## 8. Wichtige Designhinweise

- **Standortunabhängige Kommunikation**: Der Client verbindet sich über den Broker mit dem DXL-Fabric, der die Nachrichtenrouting, Themenautorisierung und Dienstentdeckung übernimmt. Der Client selbst implementiert keine Broker-Logik.
- **Sichere Übertragung**: Verbindungen verwenden MQTT über TLS, wobei die minimale TLS-Version über `_apply_tls_min_version` (`client.py:L550`) konfiguriert werden kann.
- **Wildcard-Dispatch**: Channel-Namen, die mit `#` enden, ermöglichen das Wildcard-Matching (`_has_wildcard`, `_callback_manager.py:L22`), und der `wildcarding_enabled`-Flag verfolgt, ob derzeit ein Wildcard-Channel registriert ist.
- **Routing von Antworten**: `RequestManager` registriert sich als globaler Response-Callback (`add_response_callback("", self)`), sodass er alle Antworten abfängt und sie an den korrekten synchronen Warte- oder asynchronen Callback weiterleitet.

---

## 9. Quellenverweise

- [`dxlclient/client.py`](../../../../dxlclient/client.py) — `DxlClient`-Klasse und Paho-Bridge-Funktionen (`L57`–`L659`).
- [`dxlclient/_callback_manager.py`](../../../../dxlclient/_callback_manager.py) — `_CallbackManager` und Unterklassen (`L22`–`L312`).
- [`dxlclient/_request_manager.py`](../../../../dxlclient/_request_manager.py) — `RequestManager`-Klasse (`L22`–`L226`).

*Hinweis: Die detaillierten zeilenbezogenen Interna von `fire_message` (ab `_callback_manager.py:L151`) und der untere Teil von `_request_manager.py` (ab `L143`) wurden im bereitgestellten, fundierten Kontext nicht vollständig erfasst; die oben genannten Methodensignaturen und Zeilennummern sind wörtlich aus der fundierten Quelle zitiert, während ihr internes, schrittweises Verhalten auf dem Niveau beschrieben wird, das durch die verfügbaren Auszüge gestützt wird.*