import json
from http.server import BaseHTTPRequestHandler, HTTPServer

from dispatch_api import DispatchApi
from fare_reconciler import FareReconciler, ImmutableTripError
from gps_ingestor import GpsIngestor
from spatial_grid import SpatialGrid


class DispatchHttpApi:
    # Thin HTTP shaped adapter over the four recovery modules. Routing
    # is a pure function of method, path, body and headers so tests can
    # exercise it without a socket. serve() binds it to http.server.

    def __init__(self, now=1700000000):
        self.ingestor = GpsIngestor(now=now)
        self.grid = SpatialGrid()
        self.dispatch = DispatchApi()
        self.fares = FareReconciler()
        self.now = now

    def handle(self, method, path, body=None, headers=None):
        body = body or {}
        headers = headers or {}
        if method == "GET" and path == "/health":
            return 200, {"status": "ok", "lag": self.ingestor.lag,
                         "dlq_count": len(self.ingestor.dlq),
                         "ghost_count": self.grid.ghost_count(self.now)}
        if method == "POST" and path == "/api/v1/gps/ingest":
            result = self.ingestor.ingest(body)
            return result["code"], result
        if method == "POST" and path == "/api/v1/drivers/heartbeat":
            self.grid.register(body["driver_id"], body["lat"],
                               body["lon"], body["ts"])
            return 200, {"status": "registered",
                         "driver_id": body["driver_id"]}
        if method == "POST" and path == "/api/v1/grid/reap":
            reaped = self.grid.reap_ghosts(body.get("now", self.now))
            return 200, {"reaped": reaped,
                         "ghost_count": self.grid.ghost_count(self.now)}
        if method == "POST" and path == "/api/v1/trips/accept":
            result = self.dispatch.accept(body["driver_id"],
                                          body["trip_id"])
            return result["code"], result
        if method == "POST" and path == "/api/v1/fares/reconcile":
            key = headers.get("Idempotency-Key") or body.get(
                "idempotency_key")
            if not key:
                return 400, {"status": "missing_idempotency_key"}
            if body["trip_id"] not in self.fares.trips:
                self.fares.register_trip(body["trip_id"],
                                         body["amount_cents"])
            result = self.fares.reconcile(body["trip_id"],
                                          body["amount_cents"], key)
            result = dict(result, drift_cents=self.fares.drift_cents())
            return result["code"], result
        return 404, {"status": "not_found", "path": path}


def serve(port=8080):
    api = DispatchHttpApi()

    class Handler(BaseHTTPRequestHandler):
        def _reply(self, method):
            length = int(self.headers.get("Content-Length") or 0)
            raw = self.rfile.read(length) if length else b"{}"
            try:
                body = json.loads(raw or b"{}")
            except json.JSONDecodeError:
                body = {}
            code, payload = api.handle(
                method, self.path, body, dict(self.headers))
            data = json.dumps(payload).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):
            self._reply("GET")

        def do_POST(self):
            self._reply("POST")

        def log_message(self, *args):
            pass

    HTTPServer(("0.0.0.0", port), Handler).serve_forever()


if __name__ == "__main__":
    serve()
