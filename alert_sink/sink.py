"""Tiny webhook receiver so alerts are visible with zero external accounts.

    docker compose logs -f alert-sink

To use Slack instead, change the contact point URL in grafana/provisioning/alerting/alerts.yml.
"""
import json
from http.server import BaseHTTPRequestHandler, HTTPServer


class Handler(BaseHTTPRequestHandler):
    def do_POST(self):
        body = self.rfile.read(int(self.headers.get("content-length", 0)))
        try:
            for a in json.loads(body).get("alerts", []):
                print(f"ALERT {a['status'].upper()}: {a['labels'].get('alertname')} | "
                      f"{a['annotations'].get('summary', '')}", flush=True)
        except Exception:
            print(body[:500], flush=True)
        self.send_response(200)
        self.end_headers()

    def log_message(self, *args):
        pass


if __name__ == "__main__":
    print("alert-sink listening on :8080", flush=True)
    HTTPServer(("0.0.0.0", 8080), Handler).serve_forever()
