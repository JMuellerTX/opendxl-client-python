I have gathered sufficient grounded detail from the documentation index, features, and the example files. Let me write the documentation now.

# Documentation & Examples — opendxl-client-python

## 1. Overview

The `opendxl-client-python` project ships two complementary documentation assets that together form the developer onboarding path for the DXL Python SDK:

1. **Sphinx-based SDK documentation** (`docs/sdk/`) — a structured, navigable reference covering the SDK's capabilities, installation, provisioning, Python API, authorization, and certificates.
2. **Runnable sample programs** (`examples/`) — a set of Python scripts organized by communication model and by product integration (TIE, MAR, service wrapper), each paired with a corresponding `.rst` page in the documentation.

The documentation is authored in reStructuredText (`.rst`) and rendered via Sphinx. The entry point is [`docs/sdk/index.rst`](../../../sdk/index.rst), which defines the navigation tree using `toctree` directives.

---

## 2. Documentation Structure (Navigation)

The top-level navigation is defined in [`docs/sdk/index.rst`](../../../sdk/index.rst). It is organized into the following top-level sections, each backed by a `toctree` directive:

| Section | `toctree` options | Child pages |
|---|---|---|
| **Introduction** | `:maxdepth: 1` | `overview`, `architecture`, `features`, `integrationtypes` |
| **Installation** | `:maxdepth: 1` | `installation` |
| **Provisioning** | `:maxdepth: 1` | `provisioningoverview` |
| **Command Line Interface (CLI)** — *Requires 4.0 or newer client* | `:maxdepth: 1` | `basiccliprovisioning`, `advancedcliprovisioning`, `updatingconfigfromcli` |
| **OpenDXL Broker Management Console** | `:maxdepth: 1` | `openconsoleprovisioning` |
| **External Certificate Authority (CA)** | `:maxdepth: 1` | `epoexternalcertissuance` |
| **Python API** | `:titlesonly:` | `dxlclient` |
| **Samples** | `:maxdepth: 1` (per sub-group) | `sampleconfig`, `basiceventsexample`, `basicserviceexample`, `advancedeventsexample`, `advancedserviceexample`, `servicewrapperexample`, `tiefilerepexample`, `marsearchexample`, `marsendauth` |
| **Authorization** | `:maxdepth: 1` | `topicauthoverview`, `topicauthgroupcreation`, `topicauthgrouprestrictions` |
| **Certificates** | `:maxdepth: 1` | `certcreation`, `epobrokercertsexport`, `epobrokerlistexport`, `epocaimport` |

Two `toctree` options are used throughout the index:

- `:maxdepth: 1` — limits the depth of the rendered navigation tree to a single level.
- `:titlesonly:` — used for the **Python API** section, which renders only the titles of the `dxlclient` API pages rather than their full contents.

The full set of `.rst` files present in `docs/sdk/` (28 files) is:

```
advancedcliprovisioning.rst   advancedeventsexample.rst   advancedserviceexample.rst
architecture.rst              basiccliprovisioning.rst    basiceventsexample.rst
basicserviceexample.rst       certcreation.rst            epobrokercertsexport.rst
epobrokerlistexport.rst       epocaimport.rst             epoexternalcertissuance.rst
features.rst                  index.rst                   installation.rst
integrationtypes.rst          marsearchexample.rst        marsendauth.rst
openconsoleprovisioning.rst   overview.rst                provisioningoverview.rst
sampleconfig.rst              servicewrapperexample.rst   tiefilerepexample.rst
topicauthgroupcreation.rst    topicauthgrouprestrictions.rst
topicauthoverview.rst         updatingconfigfromcli.rst
```

A `README.html` file is also present in the same directory.

---

## 3. Core SDK Features (Documented)

The `features.rst` page documents the four headline capabilities of the DXL fabric that the SDK builds upon.

### 3.1 Location Unaware

Communication between clients on the DXL fabric is based on sending "messages" to a "topic". Clients are unaware of the location of the other DXL clients they communicate with (hostname, IP address, etc.).

> For example, if a client wanted to determine the reputation for a file, it could send a request message to the topic ``/mcafee/service/tie/file/reputation``. A service would receive the request and send a response with the appropriate reputation information. All of this communication occurs without either party knowing the location of the other (they could be in the same building or on the other side of the world).

### 3.2 Persistent Connection

Connections are established from a DXL client to a DXL broker. These connections are persistent and allow for bi-directional communication. The documented benefits are:

- **Firewall Friendly** — Clients are responsible for establishing the connection to brokers (never from a broker to a client). This enables communication with previously unreachable clients; for example, a mobile client can connect to a broker exposed in a DMZ, and because the communication is bi-directional, products on the fabric can communicate back to the client (e.g., sending an agent wakeup for cloud ePO).
- **Near Real-Time Communication** — Communication on the DXL fabric is extremely efficient because the expense of continually establishing connections is eliminated.

### 3.3 Multiple Communication Models

DXL supports two different models of communication:

- **Service-based** — Point-to-point (one-to-one) request/response communication. Services are registered and exposed on the fabric and respond to requests sent by invoking clients. The client *actively* invokes the service by sending it requests. Example: the Threat Intelligence Exchange (TIE) service is exposed via DXL, allowing clients to request reputations for files and certificates.
- **Event-based** — A "publish/subscribe" model. Clients register interest by subscribing to a particular topic, and publishers periodically send events to that topic. The event is delivered to all currently subscribed clients (one-to-many). The client *passively* receives events. Example: Advanced Threat Defense (ATD) servers send events to the topic ``/mcafee/event/atd/file/report`` when they have determined the reputation for a file; TIE Server and the Enterprise Security Manager subscribe to this topic.

### 3.4 Secure Communication

Communication over the DXL fabric is secured via **TLS version 1.2** and **PKI mutual authentication**. The fabric also supports **topic-level authorization**, wherein individual topics can be restricted in terms of which clients can publish messages to and which clients can receive messages on a particular topic.

> For example, the DXL clients embedded in the Threat Intelligence Exchange servers are the only ones authorized to publish reputation change events to the topic ``/mcafee/event/tie/file/repchange``.

---

## 4. Installation (Documented)

The `installation.rst` page specifies the prerequisites and installation methods for the SDK.

### 4.1 Prerequisites

- DXL Brokers/Extensions **3.0.1+**
- Python **3.7+**
- PIP
- OpenSSL **1.0.1+**

The documentation provides a Python snippet to verify the installed OpenSSL version:

```python
import ssl
ssl.OPENSSL_VERSION
```

### 4.2 Installation Methods

The SDK can be installed either from a wheel file or from source:

```
pip install dxlclient-<version>-py2.py3-none-any.whl
```

or

```
python setup.py install
```

> **Note:** On OSX, a third-party package manager such as Brew may be required to obtain a compatible OpenSSL version.

---

## 5. Samples (Examples)

The `examples/` directory contains 13 Python files and one configuration file, organized into five sub-directories plus a shared helper. Each sample is paired with a corresponding `.rst` documentation page under `docs/sdk/`.

### 5.1 Directory Layout

```
examples/
├── __init__.py
├── common.py
├── dxlclient.config
├── basic/
│   ├── event_example.py
│   └── service_example.py
├── advanced/
│   ├── event_publisher_sample.py
│   ├── event_subscriber_sample.py
│   ├── service_invoker_sample.py
│   └── service_provider_sample.py
├── tie/
│   └── file_rep_sample.py
├── mar/
│   └── search_example.py
└── servicewrapper/
    ├── openweather_common.py
    ├── openweather_service_invoker.py
    └── openweather_service_wrapper.py
```

The mapping between sample scripts and their documentation pages is:

| Sample script | Documentation page |
|---|---|
| `basic/event_example.py` | `basiceventsexample.rst` |
| `basic/service_example.py` | `basicserviceexample.rst` |
| `advanced/event_publisher_sample.py`, `advanced/event_subscriber_sample.py` | `advancedeventsexample.rst` |
| `advanced/service_provider_sample.py`, `advanced/service_invoker_sample.py` | `advancedserviceexample.rst` |
| `servicewrapper/openweather_*.py` | `servicewrapperexample.rst` |
| `tie/file_rep_sample.py` | `tiefilerepexample.rst` |
| `mar/search_example.py` | `marsearchexample.rst` |
| `dxlclient.config` | `sampleconfig.rst` |

---

### 5.2 Basic Event Example — `examples/basic/event_example.py`

This sample demonstrates the **event-based (publish/subscribe)** communication model in a single process: it registers an event callback, then publishes a burst of events and measures the round-trip time.

Key constants and structure:

- The event topic is `/isecg/sample/basicevent`.
- `TOTAL_EVENTS` is set to `1000`.
- A `MyEventCallback` class subclasses `EventCallback` and implements `on_event`.

The callback increments a shared counter and notifies a condition variable for each received event:

```python
# L53
    class MyEventCallback(EventCallback):
        def on_event(self, event):
            with event_count_condition:
                # Print the payload for the received event
                print("Received event: " + event.payload.decode())
                # Increment the count
                event_count[0] += 1
                # Notify that the count was increment
                event_count_condition.notify_all()

# L63
    # Register the callback with the client
    client.add_event_callback(EVENT_TOPIC, MyEventCallback())

# L66
    #
    # Send events
    #

# L70
    # Record the start time
```

The script then sends 1000 `Event` objects with sequential integer payloads, waits on the condition variable until the counter reaches 1000, and prints the total elapsed time in milliseconds.

**Exposed interfaces:**
- `MyEventCallback` (class): `MyEventCallback() -> None`
- `on_event` (method): `on_event(event: Any) -> None`

---

### 5.3 Advanced Service Provider — `examples/advanced/service_provider_sample.py`

This sample demonstrates the **service-based (request/response)** communication model. It registers a service on the fabric and responds to incoming requests.

The script imports `DxlClient`, `DxlClientConfig`, `Response`, `RequestCallback`, and `ServiceRegistrationInfo`. It defines a `MyRequestCallback` class that logs incoming requests and sends a response with the payload `'Sample Response Payload'`. It creates a `ServiceRegistrationInfo` object for `/mycompany/myservice` and adds the topic `/isecg/sample/service` with the callback. The service is registered using `client.register_service_sync` with a 10-second timeout, after which the script waits for requests until the user exits.

The request callback extracts request metadata, logs it, and constructs a `Response`:

```python
# L38
        class MyRequestCallback(RequestCallback):
            def on_request(self, request):
                # Extract information from Response payload, in this sample we
                # expect it is UTF-8 encoded
                logger.info(
                    "Service Provider - Request received:\n   " +
                    "Topic: %s\n   Request ID: %s\n   Payload: %s",
                    request.destination_topic,
                    request.message_id,
                    request.payload.decode())

                # Create the Response message
                logger.info(
                    "Service Provider - Creating Response for Request ID %s on %s",
                    request.message_id, request.destination_topic)
                response = Response(request)

                # Encode string payload as UTF-8
```

**Exposed interfaces:**
- `MyRequestCallback` (class): `MyRequestCallback() -> void`
- `on_request` (method): `on_request(request: Any) -> void`

---

### 5.4 TIE File Reputation — `examples/tie/file_rep_sample.py`

This sample demonstrates invoking the **Threat Intelligence Exchange (TIE)** file reputation service, the point-to-point service-based example referenced in the features documentation.

The script imports `DxlClient`, `DxlClientConfig`, and `Message` from the `dxlclient` library. It defines a constant `FILE_REP_TOPIC` set to `/mcafee/service/tie/file/reputation`.

Two functions are exposed:

```python
# L32
def base64_from_hex(hexstr):
```
- `base64_from_hex(hexstr: Any) -> str` — converts a hexadecimal string to a base64-encoded string.

```python
# L42
def get_tie_file_reputation(client, md5_hex, sha1_hex):
```
- `get_tie_file_reputation(client: Any, md5_hex: Any, sha1_hex: Any) -> dict` — constructs a DXL `Request` object with a JSON payload containing MD5 and SHA-1 hashes, sends a synchronous request via the client, and parses the JSON response.

The main block initializes the client from a config file, connects to the fabric, and executes two reputation lookups for hardcoded hash values, printing the results as formatted JSON.

---

### 5.5 Other Samples

The remaining samples are documented in their respective `.rst` pages but their full source is not reproduced in the provided grounded context:

- **[`examples/basic/service_example.py`](../../../../examples/basic/service_example.py)** — basic service-based example (see `basicserviceexample.rst`).
- **[`examples/advanced/event_publisher_sample.py`](../../../../examples/advanced/event_publisher_sample.py)** and **[`examples/advanced/event_subscriber_sample.py`](../../../../examples/advanced/event_subscriber_sample.py)** — separate publisher and subscriber processes for the event model (see `advancedeventsexample.rst`).
- **[`examples/advanced/service_invoker_sample.py`](../../../../examples/advanced/service_invoker_sample.py)** — the client side of the service model, invoking the provider (see `advancedserviceexample.rst`).
- **[`examples/servicewrapper/openweather_common.py`](../../../../examples/servicewrapper/openweather_common.py)**, **`openweather_service_invoker.py`**, **`openweather_service_wrapper.py`** — a service-wrapper pattern example (see `servicewrapperexample.rst`).
- **[`examples/mar/search_example.py`](../../../../examples/mar/search_example.py)** — McAfee Active Response (MAR) search example (see `marsearchexample.rst`).
- **[`examples/common.py`](../../../../examples/common.py)** — shared helper utilities used across samples.
- **[`examples/dxlclient.config`](../../../../examples/dxlclient.config)** — a sample client configuration file (see `sampleconfig.rst`).

---

## 6. How Documentation and Examples Relate

The documentation and examples are tightly coupled:

1. **Conceptual grounding** — `features.rst` introduces the two communication models (service-based and event-based) and the security model (TLS 1.2, PKI mutual authentication, topic-level authorization).
2. **Practical demonstration** — the `examples/` tree provides runnable code for each model:
   - Event-based: `basic/event_example.py` (single process) and `advanced/event_publisher_sample.py` / `event_subscriber_sample.py` (separate processes).
   - Service-based: `basic/service_example.py`, `advanced/service_provider_sample.py` (provider), and `advanced/service_invoker_sample.py` (invoker).
3. **Product integrations** — `tie/file_rep_sample.py` and `mar/search_example.py` show how to consume real DXL services (TIE file reputation, MAR search), directly illustrating the "Location Unaware" and "Service-based" concepts from `features.rst`.
4. **Configuration** — `dxlclient.config` and `sampleconfig.rst` document the configuration file format required by `DxlClientConfig`.

---

## 7. Key Takeaways

- The SDK documentation is Sphinx/reStructuredText-based, with [`docs/sdk/index.rst`](../../../sdk/index.rst) as the navigation root using `toctree` directives with `:maxdepth: 1` and `:titlesonly:` options.
- The SDK's four documented features are: **Location Unaware**, **Persistent Connection**, **Multiple communication models** (service-based and event-based), and **Secure Communication** (TLS 1.2, PKI mutual authentication, topic-level authorization).
- Installation requires DXL Brokers/Extensions 3.0.1+, Python 3.7+, PIP, and OpenSSL 1.0.1+, and is performed via `pip install` of a wheel or `python setup.py install`.
- The examples are organized by communication model (basic/advanced) and by product integration (TIE, MAR, service wrapper), with each sample paired to a documentation page.
- The TIE file reputation sample (`file_rep_sample.py`) is the canonical demonstration of the service-based model, using the topic `/mcafee/service/tie/file/reputation`.

> **Note:** The full source of `installation.rst`, `overview.rst`, and several example scripts (basic service, advanced event publisher/subscriber, service invoker, MAR search, service wrapper) was not fully reproduced in the provided grounded context; the descriptions above for those items are based on the documented structure and the grounded excerpts available.