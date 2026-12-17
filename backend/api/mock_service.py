"""Run with python -m backend.api.mock_service. Fixture replay on loopback only."""
import argparse
import json
import re
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import urlsplit

from .contracts import ApiError, read_json, validate, validate_references


def lookup(records, key):
    if key not in records:
        raise ApiError(404, "NOT_FOUND", "Unknown resource")
    return records[key]


def current(event, body):
    if body["eventVersion"] != event["version"]:
        raise ApiError(409, "VERSION_CONFLICT", "The event has changed. Reload its current revision.")


class FixtureService:
    def __init__(self):
        self.events = {}
        self.scenarios = {}
        self.jobs = {}
        self.plans = {}
        self.pending = {}
        self.cases = {}
        for case in read_json("datasets/fixtures/catalog.json"):
            if "result" in case:
                self.cases[case["id"]] = (read_json(case["scenario"]), read_json(case["result"]),
                                          case.get("previous"))

    def create_event(self, body):
        validate("CreateEvent", body)
        event_id = f"event-{len(self.events) + 1}"
        event = {"eventId": event_id, "ownerId": "mock-owner", "version": 1}
        self.events[event_id] = event
        return 201, event

    def save_scenario(self, key, body):
        event = lookup(self.events, key)
        validate("SaveScenario", body)
        current(event, body)
        validate_references(body["scenario"])
        self.scenarios[key] = body["scenario"]
        event["version"] += 1
        return 200, event

    def parse(self, key, body):
        event = lookup(self.events, key)
        validate("ParseRequest", body)
        current(event, body)
        raise ApiError(503, "PARSER_UNAVAILABLE", "Use manual rule entry in mock mode.")

    def optimize(self, key, body):
        event = lookup(self.events, key)
        validate("OptimizationRequest", body)
        current(event, body)
        baseline = None
        if body["mode"] == "REPAIR":
            plan = lookup(self.plans, body["previousPlanId"])
            if (plan["eventId"] != key or plan["eventVersion"] >= event["version"]
                    or plan["result"]["status"] not in {"FEASIBLE", "OPTIMAL"}):
                raise ApiError(422, "INVALID_INPUT", "Baseline must be a feasible earlier draft of this event.")
            baseline = plan["result"]

        for scenario, result, previous in self.cases.values():
            expected_baseline = self.cases[previous][1] if previous else None
            if scenario == self.scenarios.get(key) and baseline == expected_baseline:
                break
        else:
            raise ApiError(422, "UNSUPPORTED_FIXTURE", "No recorded result for this scenario and baseline.")

        key_job = f"job-{len(self.jobs) + 1}"
        job = {"jobId": key_job, "status": "QUEUED", "eventId": key,
               "eventVersion": event["version"], "source": "MOCK"}
        self.pending[key_job] = result
        self.jobs[key_job] = job
        return 202, job

    def poll(self, key):
        job = lookup(self.jobs, key)
        if job["status"] == "RUNNING":
            plan_id = f"plan-{key.removeprefix('job-')}"
            self.plans[plan_id] = {"planId": plan_id, "eventId": job["eventId"],
                                   "eventVersion": job["eventVersion"], "result": self.pending.pop(key)}
            job.update(status="SUCCEEDED", planId=plan_id)
        elif job["status"] == "QUEUED":
            job["status"] = "RUNNING"
        return 200, job

    def publish(self, key, body):
        plan = lookup(self.plans, key)
        validate("PublishRequest", body)
        event = self.events[plan["eventId"]]
        current(event, body)
        if plan["eventVersion"] != event["version"]:
            raise ApiError(409, "VERSION_CONFLICT", "Draft belongs to an older event revision.")
        raise ApiError(409, "PUBLISH_REJECTED", "Fixture plans cannot be published.")

    def dispatch(self, method, path, body):
        if method == "POST" and path == "/events":
            return self.create_event(body)
        for verb, pattern, action in (
            ("PUT", "/events/([^/]+)/scenario", self.save_scenario),
            ("POST", "/events/([^/]+)/constraints/parse", self.parse),
            ("POST", "/events/([^/]+)/optimize", self.optimize),
            ("POST", "/plans/([^/]+)/publish", self.publish),
        ):
            match = re.fullmatch(pattern, path)
            if match and method == verb:
                return action(match[1], body)
        if method == "GET":
            match = re.fullmatch("/(jobs|plans)/([^/]+)", path)
            if match:
                return self.poll(match[2]) if match[1] == "jobs" else (200, lookup(self.plans, match[2]))
        raise ApiError(404, "NOT_FOUND", "Unknown route")


def make_server(port=8787):
    service = FixtureService()

    class Handler(BaseHTTPRequestHandler):
        def respond(self):
            try:
                body = None
                if self.command in {"POST", "PUT"}:
                    if self.headers.get_content_type() != "application/json":
                        raise ApiError(400, "INVALID_INPUT", "Expected application/json")
                    size = int(self.headers.get("Content-Length", "0"))
                    if not 0 < size <= 4_000_000:
                        raise ApiError(400, "INVALID_INPUT", "Expected a JSON body of at most 4 MB")
                    body = json.loads(self.rfile.read(size), parse_constant=reject_constant)
                status, payload = service.dispatch(self.command, urlsplit(self.path).path, body)
            except ApiError as exc:
                status, payload = exc.status, exc.body
            except (ValueError, UnicodeError):
                status, payload = 400, {"code": "INVALID_INPUT", "message": "Malformed JSON or content length"}
            data = json.dumps(payload).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("X-ReSeat-Source", "MOCK")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        do_GET = do_POST = do_PUT = respond

    return HTTPServer(("127.0.0.1", port), Handler)


def reject_constant(value):
    raise ValueError(f"Invalid JSON number {value}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8787)
    with make_server(parser.parse_args().port) as server:
        print(f"ReSeat MOCK fixture service on http://127.0.0.1:{server.server_port}", flush=True)
        server.serve_forever()
