# whatsapp-api-custom-notifier (Evolution API)

> **Backend updated:** This Home Assistant custom `notify` integration now uses **[Evolution API](https://github.com/EvolutionAPI/evolution-api)** (v2 by default, with optional v1 compatibility), replacing the previous `chrishubert/whatsapp-web-api` backend used in `v1.0`.

## Requirements

- A running **[Evolution API](https://github.com/EvolutionAPI/evolution-api)** server (v2 recommended, or v1 with `api_version: v1`)
- An active WhatsApp instance connected in Evolution API
- Your Evolution API key (`apikey`)

## Configuration (`configuration.yaml`)

### Option 1: Base URL + `instance` (recommended)

```yaml
notify:
  - platform: whatsapp-api
    name: whatsapp
    url: https://your-evolution-api.example.com
    instance: your_instance_name
    token: your_evolution_apikey
```

### Option 2: Full `sendText` endpoint URL

```yaml
notify:
  - platform: whatsapp-api
    name: whatsapp
    url: https://your-evolution-api.example.com/message/sendText/your_instance_name
    token: your_evolution_apikey
```

### Optional parameters

| Parameter | Default | Description |
| :--- | :--- | :--- |
| `instance` | — | Evolution API instance name (required unless `url` already ends with `/message/sendText/<instance>`). |
| `token` / `apikey` | — | Evolution API key sent in the `apikey` HTTP header. |
| `api_version` | `v2` | Set to `v1` if you run legacy Evolution API v1 (`textMessage` / `mediaMessage` payloads). |
| `target` | — | Default recipient number or group JID used when a service call omits `target`. |
| `timeout` | `15` | HTTP request timeout in seconds (`1`–`120`). |
| `verify_ssl` | `true` | Set to `false` for self-signed HTTPS certificates on local networks. |

## Usage examples

### Text message (individual number or group)

```yaml
action: notify.whatsapp
data:
  title: "Home Assistant"
  message: "Front door opened!"
  target: "5511999999999"
```

For WhatsApp groups, pass the full group JID ending in `@g.us`:

```yaml
action: notify.whatsapp
data:
  message: "Alert in the family group"
  target: "120363000000000000@g.us"
```

> Legacy `@c.us` suffixes and `+` / spaces / dashes in phone numbers are cleaned automatically.

### Sending media (URL or local snapshot file)

```yaml
action: notify.whatsapp
data:
  message: "Front camera snapshot"
  target: "5511999999999"
  data:
    file: "/config/www/snapshot.jpg"
```

You can also pass `url` or `media` (HTTP/HTTPS URL or Base64), plus optional `mediatype` (`image`, `video`, `document`), `mimetype`, `fileName`, `caption`, `delay`, and `linkPreview`.

## Migrating from v1.0 (`whatsapp-web-api`)

- Replace the old `/client/sendMessage/<session>` URL with your Evolution API base URL plus `instance` (or the full `/message/sendText/<instance>` endpoint).
- Set `token` (or `apikey`) to your Evolution API key (sent via the `apikey` header instead of `x-api-key`).
- Individual targets can use plain phone numbers with country and area code (for example `5511999999999`); existing `@c.us` targets still work and are normalized automatically.
