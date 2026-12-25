import html
import http.server
import json
import urllib.parse

from . import wifi

HTML_TEMPLATE = """<!DOCTYPE html>
<html>
<head>
    <meta name="viewport" content="width=device-width, initial-scale=1">
    <title>Yamper WiFi Setup</title>
    <style>
        body {{ font-family: sans-serif; background: #f0f0f5; text-align: center; margin: 0; padding: 20px; }}
        .container {{ background: white; padding: 20px; border-radius: 12px; box-shadow: 0 4px 6px rgba(0,0,0,0.1); max-width: 400px; margin: auto; }}
        h1 {{ color: #333; }}
        select, input, button {{ width: 100%; margin-top: 10px; padding: 12px; border-radius: 6px; border: 1px solid #ccc; font-size: 16px; box-sizing: border-box; }}
        button {{ background: #007bff; color: white; border: none; font-weight: bold; cursor: pointer; margin-top: 20px; }}
        button:active {{ background: #0056b3; }}
        #status {{ margin-top: 20px; font-weight: bold; color: #d9534f; }}
        .success-msg {{ color: #5cb85c !important; }}
        .error-msg {{ color: #d9534f !important; }}
        .info-msg {{ color: #5bc0de !important; }}
    </style>
</head>
<body>
    <div class="container">
        <h1>Yamper Setup</h1>
        <p>Select your WiFi network to connect Yamper to the internet.</p>
        <form id="setupForm" method="POST" action="/connect">
            <select name="ssid">
                <option value="" disabled selected>Select network...</option>
                {options}
            </select>
            <input type="text" name="manual_ssid" placeholder="Or type hidden SSID" />
            <input type="password" name="password" placeholder="WiFi Password (optional)" />
            <button type="submit">Connect</button>
        </form>
        <div id="status" class="{status_class}">{status_msg}</div>
    </div>
</body>
</html>
"""

# Module-level state
setup_complete = False
chosen_ssid = None
chosen_password = None
current_error_msg = None
cached_networks = []
MAX_FORM_BYTES = 4096


class ValidationError(ValueError):
    pass


def _has_control_chars(value):
    return any(ord(ch) < 32 or ord(ch) == 127 for ch in value)


def validate_credentials(ssid, password):
    """Validate SSID/password submitted by the captive portal.

    Returns ``(ssid, password)`` unchanged on success and raises
    ``ValidationError`` with a user-facing message otherwise.
    """
    ssid = "" if ssid is None else str(ssid)
    password = "" if password is None else str(password)

    if not ssid.strip():
        raise ValidationError("SSID is required.")
    if _has_control_chars(ssid):
        raise ValidationError("SSID contains invalid control characters.")
    if len(ssid.encode("utf-8")) > 32:
        raise ValidationError("SSID must be at most 32 bytes.")
    if _has_control_chars(password):
        raise ValidationError("Password contains invalid control characters.")
    if password and not (8 <= len(password) <= 63):
        raise ValidationError(
            "Password must be 8-63 characters (leave blank for open networks)."
        )
    return ssid, password


def _render_page(options, status_msg, status_class):
    return HTML_TEMPLATE.format(
        options=options,
        status_msg=html.escape(status_msg),
        status_class=html.escape(status_class),
    )


class PortalHandler(http.server.BaseHTTPRequestHandler):
    # Phones open idle connections that would block this single-threaded server.
    timeout = 5

    def log_message(self, format, *args):
        # Suppress logging to keep console clean
        pass

    def do_GET(self):
        if self.path == "/":
            networks = cached_networks
            options = "".join(
                f'<option value="{html.escape(n)}">{html.escape(n)}</option>'
                for n in networks
            )
            if not networks:
                options = '<option value="" disabled>No networks found</option>'

            status_msg = current_error_msg if current_error_msg else "Portal ready"
            status_class = "error-msg" if current_error_msg else "info-msg"
            html_content = _render_page(options, status_msg, status_class)

            self.send_response(200)
            self.send_header("Content-type", "text/html")
            self.end_headers()
            self.wfile.write(html_content.encode("utf-8"))
        elif self.path == "/status":
            self.send_response(200)
            self.send_header("Content-type", "application/json")
            self.end_headers()
            self.wfile.write(json.dumps({"success": setup_complete}).encode("utf-8"))
        else:
            self.send_response(404)
            self.end_headers()

    def do_POST(self):
        global setup_complete, chosen_ssid, chosen_password, current_error_msg
        if self.path != "/connect":
            self.send_response(404)
            self.end_headers()
            return

        try:
            content_length = int(self.headers.get("Content-Length", "0"))
        except (TypeError, ValueError):
            content_length = -1
        if content_length < 0 or content_length > MAX_FORM_BYTES:
            # Drain modest oversized bodies so the client can read the 400
            # instead of seeing a connection reset; close very large ones.
            if 0 < content_length <= 1_000_000:
                try:
                    self.rfile.read(content_length)
                except OSError:
                    pass
            self.close_connection = True
            self.send_response(400)
            self.send_header("Content-type", "text/html")
            self.send_header("Connection", "close")
            self.end_headers()
            self.wfile.write(
                _render_page("", "Invalid request size.", "error-msg").encode("utf-8")
            )
            return

        try:
            post_data = self.rfile.read(content_length).decode("utf-8")
        except (UnicodeDecodeError, OSError):
            self.send_response(400)
            self.send_header("Content-type", "text/html")
            self.end_headers()
            self.wfile.write(
                _render_page("", "Invalid form data.", "error-msg").encode("utf-8")
            )
            return

        fields = urllib.parse.parse_qs(post_data, keep_blank_values=True)
        ssid = fields.get("ssid", [""])[0]
        manual_ssid = fields.get("manual_ssid", [""])[0]
        password = fields.get("password", [""])[0]
        candidate_ssid = manual_ssid if manual_ssid else ssid

        try:
            ssid, password = validate_credentials(candidate_ssid, password)
        except ValidationError as exc:
            current_error_msg = str(exc)
            options = "".join(
                f'<option value="{html.escape(n)}">{html.escape(n)}</option>'
                for n in cached_networks
            )
            self.send_response(400)
            self.send_header("Content-type", "text/html")
            self.end_headers()
            self.wfile.write(
                _render_page(options, current_error_msg, "error-msg").encode("utf-8")
            )
            return

        chosen_ssid = ssid
        print(f"Portal: user submitted SSID '{chosen_ssid}'")
        chosen_password = password
        setup_complete = True

        msg = (
            f"Connecting to '{chosen_ssid}'... The setup hotspot will now close. "
            "Please wait to see if Yamper successfully connects."
        )
        options = (
            f'<option value="{html.escape(ssid)}" selected>'
            f"{html.escape(ssid)}</option>"
        )
        html_content = _render_page(options, msg, "success-msg")

        self.send_response(200)
        self.send_header("Content-type", "text/html")
        self.end_headers()
        self.wfile.write(html_content.encode("utf-8"))


def run_portal(
    port,
    error_msg=None,
    networks=None,
    server_class=http.server.HTTPServer,
    handler_class=PortalHandler,
    should_continue=lambda: True,
):
    global setup_complete, chosen_ssid, chosen_password, current_error_msg, cached_networks
    setup_complete = False
    chosen_ssid = None
    chosen_password = None
    current_error_msg = error_msg
    cached_networks = networks or []

    server_address = ("", port)

    try:
        httpd = server_class(server_address, handler_class)
        print(f"Portal running on port {port}...")
    except OSError as e:
        print(f"Failed to start portal on port {port}: {e}")
        # Try fallback port if 80 is privileged and we are not root
        if port == 80:
            print("Trying fallback port 8080...")
            server_address = ("", 8080)
            httpd = server_class(server_address, handler_class)
            print("Portal running on port 8080...")
        else:
            raise

    httpd.timeout = 1
    try:
        while not setup_complete and should_continue():
            httpd.handle_request()
    finally:
        httpd.server_close()

    if setup_complete:
        print("Portal: connection details submitted, shutting down server.")
    else:
        print("Portal: closed without connection details.")
    return chosen_ssid, chosen_password
