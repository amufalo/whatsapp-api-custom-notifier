import base64
import logging
import mimetypes
import os
import re
from urllib.parse import quote

import homeassistant.helpers.config_validation as cv
import requests
import voluptuous as vol
from homeassistant.components.notify import (
    ATTR_DATA,
    ATTR_TARGET,
    ATTR_TITLE,
    PLATFORM_SCHEMA,
    BaseNotificationService,
)

CONF_URL = "url"
CONF_TOKEN = "token"
CONF_APIKEY = "apikey"
CONF_INSTANCE = "instance"
CONF_API_VERSION = "api_version"
CONF_TIMEOUT = "timeout"
CONF_TARGET = "target"
CONF_VERIFY_SSL = "verify_ssl"

DEFAULT_API_VERSION = "v2"
DEFAULT_TIMEOUT = 15
DEFAULT_VERIFY_SSL = True

_LOGGER = logging.getLogger(__name__)

PLATFORM_SCHEMA = PLATFORM_SCHEMA.extend(
    {
        vol.Required(CONF_URL): cv.string,
        vol.Optional(CONF_TOKEN): cv.string,
        vol.Optional(CONF_APIKEY): cv.string,
        vol.Optional(CONF_INSTANCE): cv.string,
        vol.Optional(CONF_API_VERSION, default=DEFAULT_API_VERSION): vol.In(
            ["v2", "v1"]
        ),
        vol.Optional(CONF_TIMEOUT, default=DEFAULT_TIMEOUT): vol.All(
            vol.Coerce(int), vol.Range(min=1, max=120)
        ),
        vol.Optional(CONF_TARGET): vol.Any(cv.string, [cv.string]),
        vol.Optional(CONF_VERIFY_SSL, default=DEFAULT_VERIFY_SSL): cv.boolean,
    },
    extra=vol.ALLOW_EXTRA,
)


def _build_endpoints(url, instance=None):
    """Build Evolution API sendText and sendMedia endpoint URLs."""
    clean_url = url.strip().rstrip("/")
    clean_instance = instance.strip() if instance else None

    if "/message/sendText/" in clean_url:
        return (
            clean_url,
            clean_url.replace("/message/sendText/", "/message/sendMedia/", 1),
        )

    if not clean_instance:
        raise ValueError(
            "Configure 'instance' or provide a full '/message/sendText/<instance>' URL."
        )

    encoded_instance = quote(clean_instance, safe="")
    if clean_url.endswith("/message/sendText"):
        base_url = clean_url[: -len("/message/sendText")]
    else:
        base_url = clean_url

    return (
        f"{base_url}/message/sendText/{encoded_instance}",
        f"{base_url}/message/sendMedia/{encoded_instance}",
    )


def _normalize_targets(raw_targets):
    """Normalize phone numbers and WhatsApp JIDs for Evolution API."""
    if raw_targets is None:
        return []

    items = [raw_targets] if isinstance(raw_targets, str) else list(raw_targets)
    normalized = []

    for item in items:
        target = str(item).strip()
        if not target:
            continue
        if target.endswith("@c.us"):
            target = target[: -len("@c.us")]
        if "@" not in target:
            target = re.sub(r"[+\s()-]", "", target)
        if target:
            normalized.append(target)

    return normalized


def _format_text(message, title=None):
    """Format optional notification title and message body for WhatsApp."""
    body = "" if message is None else str(message)
    clean_title = "" if title is None else str(title).strip()

    if clean_title and body:
        return f"*{clean_title}*\n{body}"
    if clean_title:
        return f"*{clean_title}*"
    return body


def _extract_options(data):
    """Extract optional delivery parameters supported by Evolution API."""
    options = {}
    if data.get("delay") is not None:
        options["delay"] = int(data["delay"])

    link_preview = (
        data["linkPreview"] if "linkPreview" in data else data.get("link_preview")
    )
    if link_preview is not None:
        options["linkPreview"] = bool(link_preview)

    return options


def _resolve_media(data):
    """Resolve media source (URL, data URI, local file, or raw base64) and metadata."""
    media_source = data.get("media") or data.get("url") or data.get("file")
    if not media_source:
        return None

    media_str = str(media_source).strip()
    mimetype = data.get("mimetype")
    file_name = data.get("fileName") or data.get("filename")

    if media_str.startswith(("http://", "https://")):
        media_value = media_str
        url_path = media_str.split("?", 1)[0]
        if not file_name:
            file_name = os.path.basename(url_path) or None
        if not mimetype:
            mimetype, _ = mimetypes.guess_type(file_name or url_path)
    elif media_str.startswith("data:") and ";base64," in media_str:
        header, b64_data = media_str.split(";base64,", 1)
        media_value = b64_data
        if not mimetype:
            mimetype = header[len("data:") :] or None
    elif os.path.isfile(media_str):
        with open(media_str, "rb") as media_file:
            media_value = base64.b64encode(media_file.read()).decode("ascii")
        if not file_name:
            file_name = os.path.basename(media_str)
        if not mimetype:
            mimetype, _ = mimetypes.guess_type(media_str)
    else:
        media_value = media_str

    mediatype = data.get("mediatype") or data.get("media_type")
    if not mediatype:
        if mimetype and mimetype.startswith("image/"):
            mediatype = "image"
        elif mimetype and mimetype.startswith("video/"):
            mediatype = "video"
        else:
            mediatype = "document"

    return {
        "media": media_value,
        "mediatype": mediatype,
        "mimetype": mimetype,
        "fileName": file_name,
    }


def get_service(hass, config, discovery_info=None):
    """Get the Evolution API WhatsApp notifier service."""
    url = config.get(CONF_URL)
    token = config.get(CONF_TOKEN) or config.get(CONF_APIKEY)
    instance = config.get(CONF_INSTANCE)
    api_version = config.get(CONF_API_VERSION, DEFAULT_API_VERSION)
    timeout = config.get(CONF_TIMEOUT, DEFAULT_TIMEOUT)
    default_targets = config.get(CONF_TARGET)
    verify_ssl = config.get(CONF_VERIFY_SSL, DEFAULT_VERIFY_SSL)

    try:
        return WhatsappApiNotificationService(
            url=url,
            token=token,
            instance=instance,
            api_version=api_version,
            timeout=timeout,
            default_targets=default_targets,
            verify_ssl=verify_ssl,
        )
    except ValueError as ex:
        _LOGGER.error("Invalid Evolution API configuration: %s", ex)
        return None


class WhatsappApiNotificationService(BaseNotificationService):
    """Home Assistant notification service backed by Evolution API."""

    def __init__(
        self,
        url,
        token=None,
        instance=None,
        api_version=DEFAULT_API_VERSION,
        timeout=DEFAULT_TIMEOUT,
        default_targets=None,
        verify_ssl=DEFAULT_VERIFY_SSL,
    ):
        self._send_text_url, self._send_media_url = _build_endpoints(url, instance)
        self._url = self._send_text_url
        self.token = token
        self._api_version = api_version
        self._timeout = timeout
        self._default_targets = _normalize_targets(default_targets)
        self._verify_ssl = verify_ssl

    def _build_headers(self):
        headers = {"Content-Type": "application/json"}
        if self.token:
            headers["apikey"] = self.token
        return headers

    def _build_payload(self, target, text, data):
        options = _extract_options(data)
        media_info = _resolve_media(data)

        if media_info:
            caption = data.get("caption")
            if caption is None:
                caption = text

            if self._api_version == "v1":
                media_message = {
                    "mediatype": media_info["mediatype"],
                    "media": media_info["media"],
                }
                if caption:
                    media_message["caption"] = caption
                if media_info["fileName"]:
                    media_message["fileName"] = media_info["fileName"]
                payload = {"number": target, "mediaMessage": media_message}
                if options:
                    payload["options"] = options
                return self._send_media_url, payload

            payload = {
                "number": target,
                "mediatype": media_info["mediatype"],
                "media": media_info["media"],
            }
            if media_info["mimetype"]:
                payload["mimetype"] = media_info["mimetype"]
            if caption:
                payload["caption"] = caption
            if media_info["fileName"]:
                payload["fileName"] = media_info["fileName"]
            payload.update(options)
            return self._send_media_url, payload

        if self._api_version == "v1":
            payload = {"number": target, "textMessage": {"text": text}}
            if options:
                payload["options"] = options
            return self._send_text_url, payload

        payload = {"number": target, "text": text}
        payload.update(options)
        return self._send_text_url, payload

    def send_message(self, message="", **kwargs):
        """Send a WhatsApp message (text or media) via Evolution API."""
        targets = _normalize_targets(kwargs.get(ATTR_TARGET))
        if not targets:
            targets = self._default_targets

        if not targets:
            _LOGGER.error("No target specified for WhatsApp notification.")
            return

        data = kwargs.get(ATTR_DATA)
        extra_data = data if isinstance(data, dict) else {}
        text = _format_text(message, kwargs.get(ATTR_TITLE))
        headers = self._build_headers()

        for target in targets:
            endpoint = None
            payload = None
            try:
                endpoint, payload = self._build_payload(target, text, extra_data)
                response = requests.post(
                    endpoint,
                    json=payload,
                    headers=headers,
                    timeout=self._timeout,
                    verify=self._verify_ssl,
                )
                response.raise_for_status()
                _LOGGER.info("WhatsApp message sent to %s", target)
            except (requests.exceptions.RequestException, OSError, ValueError) as ex:
                error_response = (
                    ex.response.text
                    if isinstance(ex, requests.exceptions.RequestException)
                    and ex.response is not None
                    else "No response body"
                )
                _LOGGER.error(
                    "Error sending Evolution API notification to %s (%s). Exception: %s | Response: %s",
                    target,
                    endpoint,
                    ex,
                    error_response,
                )
