# Dienstregistrierung und -aufruf

## 1. Übersicht

Das Modul **Dienstregistrierung und -aufruf** ist ein zentraler Geschäftsbereich des `opendxl-client-python`-SDKs. Es stellt den Mechanismus bereit, mit dem Python-Anwendungen Dienste in das McAfee/Trellix Data Exchange Layer (DXL)-Fabric exponieren und umgekehrt Dienste aufrufen, die von anderen Clients exponiert werden.

DXL-Dienste werden dem Fabric auf ähnliche Weise wie RESTful Webdienste exponiert und aufgerufen. Die Kommunikation zwischen einem aufrufenden Client und einem DXL-Dienst ist **eins-zu-eins (Request/Response)**. Jeder Dienst wird durch die „Topics“ identifiziert, auf die er antwortet; jedes Topic kann als eine Methode verstanden werden, die von einem entfernten Client auf dem Dienst „aufgerufen“ wird. Mehrere Dienstinstanzen können sich im Fabric registrieren, die auf dieselben Topics antworten, und das Fabric wählt die jeweilige Instanz aus, an die der Request geroutet wird (standardmäßig Round-Robin), was Skalierbarkeit und Fehlertoleranz ermöglicht.

Das Modul ist in einer einzigen Quelldatei implementiert:

- [`dxlclient/service.py`](../../../../dxlclient/service.py) — enthält die öffentliche `ServiceRegistrationInfo`-Klasse und die interne `_ServiceRegistrationHandler`-Klasse.

Es ist eng mit dem **DXL Communication Core** ([`dxlclient/client.py`](../../../../dxlclient/client.py), [`dxlclient/_callback_manager.py`](../../../../dxlclient/_callback_manager.py), [`dxlclient/_request_manager.py`](../../../../dxlclient/_request_manager.py)) und dem **DXL Protocol & Data Model** ([`dxlclient/message.py`](../../../../dxlclient/message.py)) gekoppelt und hängt für die zugrunde liegende sichere MQTT-Verbindung vom Bereich **Client Configuration & Identity** ab.

## 2. Modulstruktur

Das Modul stellt zwei Klassen bereit:

| Klasse | Sichtbarkeit | Verantwortung |
|-------|-----------|----------------|
| `ServiceRegistrationInfo` | Öffentlich | Stellt einen zu registrierenden Dienst dar; hält Topics, Callbacks, Metadaten, TTL und den Registrierungsstatus. |
| `_ServiceRegistrationHandler` | Intern (privat) | Verwaltet die timerbasierte Re-Registrierungslogik und die Request-Callback-Weiterleitung für einen registrierten Dienst. |

Beide Klassen erben von `_BaseObject` (definiert in [`dxlclient/__init__.py`](../../../../dxlclient/__init__.py)), die am `_ObjectTracker`-Singleton zur Überwachung des Objektbaus und der Objektzerstörung teilnimmt.

### 2.1 `ServiceRegistrationInfo`

Definiert in [`dxlclient/service.py:L26`](../../../../dxlclient/service.py#L26):

```python
class ServiceRegistrationInfo(_BaseObject):
```

Die Klassendokumentation (`L27`–`L88`) beschreibt das Request/Response-Modell, das Konzept „Topic als Methode“ sowie das Verhalten der Round-Robin-Lastverteilung und enthält zwei ausgearbeitete Beispiele (einen Diensteanbieter und einen Dienstaufrufer).

**Konstruktor** (`L92`):

```python
def __init__(self, client, service_type):
```

- `client` — die Instanz von `dxlclient.client.DxlClient`, die diesen Service bereitstellt.
- `service_type` — ein textueller Name für den Service, z. B. `"/mycompany/myservice"`.

Der Konstruktor löst `ValueError("Undefined service name")` aus, wenn `service_type` falsy ist. Er initialisiert den folgenden internen Zustand:

- `self._service_type` — das Präfix für den Servicetyp/den Namen.
- `self._service_id` — eine eindeutige Service-ID, die über `UuidGenerator.generate_id_as_string()` generiert wird.
- `self._callbacks_by_topic` — ein Wörterbuch, das Topics auf Mengen von `RequestCallback`-Instanzen abbildet.
- `self._metadata` — ein Wörterbuch aus Name-Wert-Paaren, die als Teil der Registrierung gesendet werden.
- `self._destination_tenant_guids` — eine Liste von Ziel-Tenant-Identifiern.
- `self._ttl` — die Time-To-Live-Dauer der Registrierung, standardmäßig `60` Minuten.
- `self._ttl_lower_limit` — die minimale TTL, standardmäßig `10` Minuten.
- `self._dxl_client` — die interne Client-Referenz.
- `self._registration_sync` — ein `Condition`-Objekt, das verwendet wird, um zu blockieren, bis sich der Registrierungszustand ändert.
- `self._registration_occurred` / `self._unregistration_occurred` — boolesche Zustandsflags.
- `self._destroy_lock` (ein `RLock`) und `self._destroyed` — Schutzmechanismen für die Zerstörung.

### 2.2 `_ServiceRegistrationHandler`

Diese interne Klasse verwaltet den Lebenszyklus eines registrierten Services auf der Fabric. Ihr Konstruktor akzeptiert eine `client`- und eine `service`-Referenz (`ServiceRegistrationInfo`). Sie kopiert `service_type`, `service_id`, `topics` und `metadata` des Services, setzt eine `ttl_grace_period` (Standard: `10` Minuten) und instanziiert einen `_RequestCallbackManager` (`self.request_callbacks`). Sie iteriert über `service._callbacks_by_topic` und registriert jeden Callback beim Request-Callback-Manager über `self.request_callbacks.add_callback(channel, callback)`. Sie verwaltet einen `ttl_timer` (ein `Timer`-Thread), eine `register_time`, eine `ttl` und ein `RLock` (`self.lock`).

## 3. Öffentliche API

### 3.1 Eigenschaften

| Eigenschaft | Zeile | Beschreibung |
|----------|------|-------------|
| `service_type` | `L164` | Der textuelle Name des Dienstes (z. B. `"/mycompany/myservice"`). |
| `service_id` | `L171` | Eine eindeutige Kennung für die Dienstinstanz, die bei der Konstruktion automatisch generiert wird. |
| `metadata` (Getter) | `L179` | Ein Wörterbuch aus Name-Wert-Paaren, das als Teil der Registrierung gesendet wird; wird verwendet, um z. B. Produktversionsinformationen bereitzustellen. |
| `metadata` (Setter) | `L189` | Weist das Metadaten-Wörterbuch zu. |
| `ttl` (Getter) | `L193` | Das Intervall (in Minuten), in dem der Client den Dienst automatisch neu registriert (Standard: 60 Minuten). |
| `ttl` (Setter) | `L201` | Weist den TTL-Wert zu. |
| `topics` | `L205` | Gibt ein Tupel mit den Themen zurück, auf die der Dienst antwortet. |
| `destination_tenant_guids` (Getter) | `L245` | Die Menge der Tenant-Kennungen, für die der Dienst verfügbar ist; begrenzt, welche Tenants den Dienst aufrufen können. |

### 3.2 Methoden zur Themenregistrierung

**`add_topic`** (`L211`):

```python
def add_topic(self, topic, callback):
```

Registriert ein einzelnes Topic, auf das der Service reagieren soll, zusammen mit dem `dxlclient.callbacks.RequestCallback`, das aufgerufen wird, wenn eine `dxlclient.message.Request`-Nachricht empfangen wird. Die Implementierung verwendet ein `try`/`except KeyError`/`finally`-Muster: Sie ruft die bestehende Menge von Callbacks für das Topic ab (und erstellt eine neue leere `set()`, falls das Topic noch nicht vorhanden ist) und fügt im `finally`-Block den übergebenen `callback` zu dieser Menge hinzu. Dadurch können mehrere Callbacks demselben Topic zugeordnet werden.

**`add_topics`** (`L229`):

```python
def add_topics(self, callbacks_by_topic):
```

Registriert eine Menge von Themen zusammen mit den zugehörigen `RequestCallback`-Instanzen, die als Wörterbuch übergeben werden. Es wird ein `ValueError("Channel and callback should be a dictionary")` ausgelöst, wenn das Argument kein `dict` ist, und ein `ValueError("Undefined channel")`, wenn das Wörterbuch leer ist. Anschließend werden die Einträge des Wörterbuchs durchlaufen (über `iter_dict_items`) und jeder Eintrag an `add_topic` delegiert.

### 3.3 Methoden für den Registrierungsstatus

Diese Methoden verwenden das `Condition`-Objekt (`self._registration_sync`), um zu blockieren, bis sich der Registrierungsstatus ändert:

- **`_wait_for_registration_notification`** — wartet auf eine Registrierungsbenachrichtigung (registrieren oder abmelden) für eine gegebene `wait_time`; löst `DxlException("Timeout waiting for service related notification")` aus, wenn `wait_time` nicht größer als null ist.
- **`_wait_for_registration`** (`L271`) — wartet darauf, dass der Service beim Broker zum ersten Mal registriert wird, und wiederholt den Vorgang in einer Schleife, bis `self._registration_occurred` innerhalb des übergebenen `timeout` den Wert true annimmt.
- **`_notify_registration_succeeded`** — wird aufgerufen, wenn der Service erfolgreich registriert wurde; setzt `_registration_occurred = True`, `_unregistration_occurred = False` und ruft `notify_all()` auf.
- **`_wait_for_unregistration`** — wartet darauf, dass der Service beim Broker zum ersten Mal abgemeldet wird, und wiederholt den Vorgang in einer Schleife, bis `self._unregistration_occurred` den Wert true annimmt.
- **`_notify_unregistration_succeeded`** — wird aufgerufen, wenn der Service erfolgreich abgemeldet wurde; setzt `_registration_occurred = False`, `_unregistration_occurred = True` und ruft `notify_all()` auf.

### 3.4 Zerstörung

- **`__del__`** (`L140`) — der Destruktor; ruft `super().__del__()` und anschließend `self._destroy()` auf.
- **`_destroy`** (`L145`) — zerstört die Service-Registrierung. Geschützt durch `self._destroy_lock`, meldet es den Service von der Fabric ab (über `self._dxl_client.unregister_service_async(self)`), wenn `unregister` true ist und ein Client vorhanden ist, wobei Ausnahmen unterdrückt werden (diese können auftreten, wenn ein Service abgemeldet wird, der nie registriert wurde). Anschließend wird die Client-Referenz auf null gesetzt und `_destroyed = True` festgelegt.

## 4. Service-Registrierungsablauf

Der Registrierungsablauf wird über die Domäne **Service Registration & Invocation** und die Domäne **DXL Communication Core** orchestriert:

1. **Registrierung erstellen und konfigurieren** — Eine Instanz von `ServiceRegistrationInfo` wird mit einer Client-Referenz und dem Servicetyp erstellt. Themen mit den zugehörigen Request-Callbacks werden über `add_topic` / `add_topics` hinzugefügt (`dxlclient/service.py:ServiceRegistrationInfo.add_topic`).
2. **Neuregistrierung starten** — Der `_ServiceRegistrationHandler` startet einen `Timer`-Thread, der basierend auf der konfigurierten TTL periodisch Neuregistrierungsanfragen sendet, um den Service auf dem Fabric am Leben zu erhalten (`dxlclient/service.py:_ServiceRegistrationHandler`).
3. **Registrierung an das Fabric senden** — Die Registrierungsanfrage wird über die MQTT-Verbindung an das DXL-Fabric gesendet (`dxlclient/client.py:DxlClient.send_event`).

Die Methode `send_register_service_request` des Handlers löst `DxlException("Client not defined")` aus, wenn kein Client vorhanden ist, und führt die Registrierung unter `self.lock` aus.

## 5. Service-Aufrufablauf

Der Service-Aufruf ist das Request/Response-Pendant zur Registrierung. Wie im Docstring-Beispiel von `ServiceRegistrationInfo` dokumentiert (`L63`–`L88`):

**Provider-Seite** — Eine `RequestCallback`-Unterklasse implementiert `on_request(self, request)`, extrahiert Informationen aus der Anfrage, erstellt eine `Response(request)`, befüllt `res.payload` und sendet diese über `dxl_client.send_response(res)`. Der Service wird mit `dxl_client.register_service_sync(info, 10)` registriert (wartet bis zu 10 Sekunden auf den Abschluss der Registrierung).

**Invoker-Seite** — Eine `Request`-Nachricht wird für das Zieltopic erstellt, deren Payload befüllt und synchron über `res = dxl_client.sync_request(req)` gesendet. Der Aufrufer prüft anschließend `res.message_type != Message.MESSAGE_TYPE_ERROR`, bevor `res.payload` gelesen wird.

Der Aufruf stützt sich auf das Submodul **Request Lifecycle Management** ([`dxlclient/_request_manager.py`](../../../../dxlclient/_request_manager.py)) für `sync_request` / `async_request` / `wait_for_response` sowie auf das Submodul **Message Dispatching** ([`dxlclient/_callback_manager.py`](../../../../dxlclient/_callback_manager.py)) für die Weiterleitung eingehender Anfragen an die registrierten `RequestCallback`-Instanzen.

<!-- UNUEBERSETZT: Inline-Code veraendert (fehlt ['Message', 'Request', 'ErrorResponse'], neu [' — stellt die Nachrichtentypen ', ', ', ', ']) -->
## 6. Re-registration and TTL

The `_ServiceRegistrationHandler` uses a `Timer` thread (`self.ttl_timer`) to periodically send re-registration requests based on the configured TTL. The `ServiceRegistrationInfo` defaults to a TTL of `60` minutes with a lower limit of `10` minutes, and the handler maintains a `ttl_grace_period` of `10` minutes. This keeps the service alive on the fabric; when the handler is destroyed, it removes all registered callbacks from the request-callback manager and triggers the service's `_destroy` to ensure proper cleanup and unregistration.

## 7. Dependencies

- **[`dxlclient/_callback_manager.py`](../../../../dxlclient/_callback_manager.py)** — provides `_RequestCallbackManager`, used by `_ServiceRegistrationHandler` to route incoming requests to callbacks.
- **[`dxlclient/_uuid_generator.py`](../../../../dxlclient/_uuid_generator.py)** — provides `UuidGenerator.generate_id_as_string()` for the unique `service_id`.
- **[`dxlclient/callbacks.py`](../../../../dxlclient/callbacks.py)** — provides the `RequestCallback` base class.
- **[`dxlclient/message.py`](../../../../dxlclient/message.py)** — provides `Message`, `Request`, and `ErrorResponse` message types.
- **[`dxlclient/exceptions.py`](../../../../dxlclient/exceptions.py)** — provides `DxlException`.
- **[`dxlclient/client.py`](../../../../dxlclient/client.py)** — provides `DxlClient` methods `register_service_sync`, `unregister_service_async`, `send_event`, `send_response`, and `sync_request`.
- **[`dxlclient/__init__.py`](../../../../dxlclient/__init__.py)** — provides `_BaseObject` (and the `_ObjectTracker` singleton).

## 8. Sequence Diagram

```mermaid
sequenceDiagram
    participant App as "Anwendung"
    participant SRI as "ServiceRegistrationInfo"
    participant Handler as "_ServiceRegistrationHandler"
    participant Client as "DxlClient"
    participant Fabric as "DXL Fabric (Broker)"

    App->>SRI: "ServiceRegistrationInfo(client, service_type)"
    App->>SRI: "add_topic(topic, callback)"
    App->>Client: "register_service_sync(info, timeout)"
    Client->>Handler: "Handler erstellen"
    Handler->>Client: "send_register_service_request()"
    Client->>Fabric: "MQTT-Registrierungsanfrage"
    Fabric-->>Client: "Registrierungsbestätigung"
    Client-->>SRI: "_notify_registration_succeeded()"
    SRI-->>App: "Registrierung abgeschlossen"

    loop "alle TTL (Standard 60 min)"
        Handler->>Client: "erneute Registrierung (Timer-Thread)"
        Client->>Fabric: "MQTT-erneute Registrierung"
    end

    App->>Client: "sync_request(req)"
    Client->>Fabric: "MQTT-Anfrage"
    Fabric-->>Client: "MQTT-Antwort"
    Client-->>App: "Antwort"
```

## 9. Wichtige Designhinweise

- **Eins-zu-eins-Request/Response**: Die DXL-Dienstkommunikation ist strikt auf Request/Response ausgelegt und unterscheidet sich vom Eins-zu-viele-Ereignismodell, das vom Ereignisveröffentlichungsfluss verarbeitet wird.
- **Topic als Methode**: Jedes Topic, auf das ein Dienst antwortet, verhält sich wie eine aufrufbare Methode; pro Topic können mehrere Callbacks registriert werden.
- **Lastverteilung**: Wenn mehrere Instanzen auf dieselben Topics antworten, leitet das Fabric Requests standardmäßig round-robin weiter (außer, der Client überschreibt dieses Verhalten).
- **Thread-sichere Zustände**: Zustandsübergänge bei der Registrierung werden über ein `Condition`-Objekt koordiniert, und die Zerstörung wird durch eine `RLock` abgesichert, um eine doppelte Zerstörung zu verhindern.
- **Tenant-Umfang**: Die Eigenschaft `destination_tenant_guids` ermöglicht es, einzuschränken, welche Tenants den Dienst aufrufen können.

> Hinweis: Die genauen internen Implementierungsdetails von `_ServiceRegistrationHandler.send_register_service_request` – abgesehen von der Client-Präsenzprüfung und der Lock-Akquise – sowie der vollständige Code der TTL-Timer-Planungslogik sind in den bereitgestellten Quellen nicht vollständig dokumentiert.